"""Confirmable, fail-closed gallery category moves that preserve global image IDs."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

try:
    from .gallery_safety import (
        RenameStep, compare_gallery_paths, git_blob_sha,
        is_remote_gallery_image_path, resolve_gallery_image_path,
        resolve_gallery_category_dir,
    )
except ImportError:
    from gallery_safety import (
        RenameStep, compare_gallery_paths, git_blob_sha,
        is_remote_gallery_image_path, resolve_gallery_image_path,
        resolve_gallery_category_dir,
    )

MAX_MIGRATION_IMAGES = 50


@dataclass(frozen=True)
class MigrationItem:
    source: str
    target: str
    blob_sha: str


def parse_migration_request(tail: str) -> tuple[str, str, tuple[int, ...]]:
    """Syntax: /迁移图片 <source> <target> <1,2,5-8>. No guessed categories."""
    fields = tail.split()
    if len(fields) != 3:
        raise ValueError("格式：/迁移图片 原分类 目标分类 12,15-17")
    source, target, expression = fields
    if not re.fullmatch(r"[0-9,\-]+", expression):
        raise ValueError("图片编号请用逗号或短横线，例如 12,15-17")
    numbers: set[int] = set()
    for part in expression.split(","):
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not match:
            raise ValueError("编号格式错误，例如 12,15-17")
        start = int(match.group(1))
        end = int(match.group(2)) if match.group(2) else start
        if start < 1 or end < start or end - start >= MAX_MIGRATION_IMAGES:
            raise ValueError("编号必须为正数，区间必须递增，最多 50 张")
        numbers.update(range(start, end + 1))
        if len(numbers) > MAX_MIGRATION_IMAGES:
            raise ValueError("每次最多迁移 50 张图片")
    if not numbers:
        raise ValueError("没有有效的图片编号")
    return source, target, tuple(sorted(numbers))


class GalleryMigration:
    def __init__(self, store, sync, remote):
        self.store = store
        self.sync = sync
        self.remote = remote

    def preview(self, source: str, target: str, numbers: tuple[int, ...]) -> tuple[MigrationItem, ...]:
        return self._preview(source, target, numbers, allow_cached_sha=True)

    def _preview(
        self, source: str, target: str, numbers: tuple[int, ...],
        *, paths: list[Path] | None = None, allow_cached_sha: bool = False,
    ) -> tuple[MigrationItem, ...]:
        root = self.store.gallery_root
        if (
            source == target or source == "generated" or target == "generated"
            or not source or not target or source in {".", ".."} or target in {".", ".."}
            or any(char in source + target for char in "/\\:\x00")
            or self.store._sanitize(source) != source
            or self.store._sanitize(target) != target
        ):
            raise ValueError("原分类或目标分类无效，且不能迁移到自身")
        source_dir = resolve_gallery_category_dir(root, source)
        target_dir = resolve_gallery_category_dir(root, target)
        if source_dir is None or target_dir is None or not source_dir.is_dir():
            raise ValueError("原分类不存在，或分类路径不安全")
        existing = self.store.list_category_names()
        if any(c.lower() == target.lower() and c != target for c in existing):
            raise ValueError("目标分类与已有分类仅大小写不同，请使用现有分类原名")
        if not numbers or len(numbers) > MAX_MIGRATION_IMAGES or len(numbers) != len(set(numbers)):
            raise ValueError("迁移数量无效（每次最多 50 张）")
        wanted = set(numbers)
        matches: dict[int, Path] = {}
        # Enforce global numeric identity; do not silently choose among duplicate IDs.
        for path in paths if paths is not None else self.store.iter_image_files():
            if path.stem.isdigit() and int(path.stem) in wanted:
                number = int(path.stem)
                if number in matches:
                    raise ValueError(f"全图库存在重复编号 {number}，请先检查图库")
                matches[number] = path
        items: list[MigrationItem] = []
        for number in sorted(wanted):
            path = matches.get(number)
            if path is None:
                raise ValueError(f"编号 {number} 不存在")
            if path.parent != source_dir:
                raise ValueError(f"编号 {number} 不在【{source}】分类")
            safe_source = resolve_gallery_image_path(root, source, path.name)
            safe_target = resolve_gallery_image_path(root, target, path.name)
            if safe_source != path or safe_target is None or safe_target.exists():
                raise ValueError(f"编号 {number} 的路径不安全或目标文件已存在")
            try:
                blob_sha = self.store.verified_git_sha_cached(path) if allow_cached_sha else None
                if blob_sha is None:
                    blob_sha = git_blob_sha(path.read_bytes())
            except OSError as exc:
                raise ValueError(f"无法读取编号 {number} 的图片") from exc
            items.append(MigrationItem(
                f"gallery/{source}/{path.name}",
                f"gallery/{target}/{path.name}",
                blob_sha,
            ))
        return tuple(items)

    def _commit_github(
        self, items: tuple[MigrationItem, ...], tree: list[dict],
        manifest_payload: bytes, head_sha: str, base_tree_sha: str,
    ) -> tuple[bool, str]:
        source_category = items[0].source.split("/")[1]
        target_category = items[0].target.split("/")[1]
        paths = {str(entry.get("path", "")): entry for entry in tree}
        for category in ("gallery", f"gallery/{source_category}"):
            entry = paths.get(category, {})
            if entry.get("type") != "tree" or not entry.get("sha"):
                return False, "远程分类 tree 不完整"
        target_entry = paths.get(f"gallery/{target_category}")
        if target_entry is not None and (target_entry.get("type") != "tree" or not target_entry.get("sha")):
            return False, "远程目标分类不是有效目录"
        # The base tree is immutable. Reuse the existing image blobs and
        # update both categories plus the manifest with a single root-tree delta.
        manifest_sha = self.remote.create_github_blob(manifest_payload)
        if not manifest_sha:
            return False, "无法创建远程索引 blob"
        changes = [
            {"path": item.target, "mode": "100644", "type": "blob", "sha": item.blob_sha}
            for item in items
        ] + [
            {"path": item.source, "mode": "100644", "type": "blob", "sha": None}
            for item in items
        ]
        changes.append({
            "path": self.sync.manifest_path, "mode": "100644", "type": "blob", "sha": manifest_sha,
        })
        new_root_sha = self.remote.create_github_tree(base_tree_sha, changes)
        if not new_root_sha:
            return False, "创建原子迁移 tree 失败"
        commit_sha = self.remote.create_github_commit(
            f"Move {len(items)} gallery images from {source_category} to {target_category}",
            new_root_sha, head_sha,
        )
        if not commit_sha:
            return False, "创建 GitHub commit 失败"
        # Check the ref just before publishing. A non-force PATCH enforces the
        # parent relationship and prevents concurrent branch updates being lost.
        if self.remote.get_github_head_sha() != head_sha:
            return False, "提交前 GitHub HEAD 已变化"
        self.remote.ref_update_outcome = None
        if not self.remote.update_github_ref(commit_sha):
            if self.remote.ref_update_outcome != "uncertain" or self.remote.get_github_head_sha() != commit_sha:
                return False, "更新 GitHub ref 未确认；请先执行 /立即同步 核对"
        return True, commit_sha

    def execute(self, items: tuple[MigrationItem, ...]) -> dict[str, object]:
        """Revalidate a preview; remote mode uses a single GitHub commit."""
        if not items:
            return {"ok": False, "error": "迁移清单为空"}
        if not self.sync.sync_lock.acquire(blocking=False):
            return {"ok": False, "busy": True, "error": "同步任务运行中，请稍后重试"}
        start = time.perf_counter()
        try:
            # The lock order matches upload paths: local write lock before remote mutation lock.
            with self.sync.gallery_write_lock, self.sync.mutation_lock:
                source = items[0].source.split("/")[1]
                target = items[0].target.split("/")[1]
                numbers = tuple(int(Path(item.source).stem) for item in items)
                try:
                    local_paths = self.store.iter_image_files()
                    # Confirmation never trusts a cached SHA, and reuses the same
                    # fresh filesystem snapshot for the remote path-set check.
                    if self._preview(source, target, numbers, paths=local_paths) != items:
                        raise ValueError("预览后源文件、目标文件或图片内容发生变化")
                except ValueError as exc:
                    return {"ok": False, "error": str(exc)}
                local_checked_at = time.perf_counter()
                remote_mode = bool(self.sync.git_sync_enabled)
                if remote_mode and self.remote.platform() != "github":
                    return {"ok": False, "error": "开启远程同步时，仅支持 GitHub 原子迁移；Gitee 暂不支持"}
                plan = tuple(RenameStep(item.source, item.target) for item in items)
                tree: list[dict] = []
                manifest_payload = b""
                head_sha = base_tree_sha = ""
                if remote_mode:
                    head = self.remote.get_head_commit_and_tree()
                    if not head:
                        return {"ok": False, "error": "无法确认 GitHub 分支状态"}
                    head_sha, base_tree_sha = head
                    raw_tree = self.remote.list_tree_at(base_tree_sha)
                    if raw_tree is None:
                        return {"ok": False, "error": "GitHub tree 不可用或被截断"}
                    tree = raw_tree
                    remote_images = {
                        str(e.get("path", "")): str(e.get("sha", ""))
                        for e in tree
                        if e.get("type") == "blob"
                        and is_remote_gallery_image_path(str(e.get("path", "")), self.sync.image_suffixes)
                        and len(str(e.get("path", "")).split("/")) == 3
                    }
                    local_images = [
                        self.store.hash_index_key(p) for p in local_paths
                    ]
                    diff = compare_gallery_paths(
                        [p for p in local_images if p], remote_images.keys()
                    )
                    if not diff.is_clean:
                        return {"ok": False, "error": "本地与 GitHub 图片路径集合不一致，请先执行 /立即同步 检查差异"}
                    occupied_remote_paths = {str(entry.get("path", "")) for entry in tree}
                    for item in items:
                        if remote_images.get(item.source) != item.blob_sha or item.target in occupied_remote_paths:
                            return {"ok": False, "error": "远端源图片内容已变化或目标路径被占用"}
                    manifest_entry = next(
                        (e for e in tree if e.get("path") == self.sync.manifest_path), None
                    )
                    if not manifest_entry or manifest_entry.get("type") != "blob":
                        return {"ok": False, "error": "缺少 GitHub 感知索引，迁移已取消"}
                    raw_manifest = self.remote.get_github_blob(str(manifest_entry.get("sha", "")))
                    if raw_manifest is None or git_blob_sha(raw_manifest) != manifest_entry.get("sha"):
                        return {"ok": False, "error": "GitHub 感知索引读取失败或已变化"}
                    try:
                        manifest = json.loads(raw_manifest.decode("utf-8"))
                        if not isinstance(manifest, dict) or manifest.get("algorithm") != self.sync.manifest_algorithm:
                            raise ValueError("感知索引算法不一致")
                        files = manifest.get("files")
                        if not isinstance(files, dict):
                            raise ValueError("感知索引格式无效")
                        files = dict(files)
                        for item in items:
                            entry = files.get(item.source)
                            if not isinstance(entry, dict) or not entry.get("perceptual_hash") or item.target in files:
                                raise ValueError("迁移图片在感知索引中缺失，或目标已占用")
                            files[item.target] = files.pop(item.source)
                        manifest["files"] = files
                        manifest_payload = json.dumps(
                            manifest, ensure_ascii=False, separators=(",", ":"), sort_keys=True
                        ).encode("utf-8")
                    except (UnicodeError, ValueError, TypeError) as exc:
                        return {"ok": False, "error": f"无法安全迁移感知索引：{exc}"}
                remote_checked_at = time.perf_counter()
                try:
                    staged = self.sync.stage_local_renumber(plan)
                except Exception as exc:
                    return {"ok": False, "error": f"本地文件准备失败：{exc}"}
                if remote_mode:
                    try:
                        committed, detail = self._commit_github(
                            items, tree, manifest_payload, head_sha, base_tree_sha
                        )
                    except Exception as exc:
                        self.sync.rollback_local_renumber(staged)
                        return {"ok": False, "error": f"远端操作异常，本地已恢复：{type(exc).__name__}"}
                    if not committed:
                        self.sync.rollback_local_renumber(staged)
                        return {"ok": False, "error": f"GitHub 迁移未确认：{detail}；本地源文件已恢复"}
                try:
                    self.sync.finish_local_renumber(staged)
                except Exception as exc:
                    self.sync.rollback_local_renumber(staged)
                    return {"ok": False, "error": (
                        f"远端{'已提交' if remote_mode else '未启用'}，但本地整理失败：{exc}；"
                        "保留了可恢复的文件，请检查本地并执行 /立即同步"
                    )}
                self.sync.remap_renumber_state(plan, save=not remote_mode)
                if remote_mode:
                    for item in items:
                        self.remote.sha_cache[item.target] = item.blob_sha
                        self.remote.sha_cache.pop(item.source, None)
                        try:
                            self.store.remember_verified_remote_content(
                                item.target,
                                (self.store.gallery_root.parent / item.target).read_bytes(),
                                item.blob_sha, save=False
                            )
                        except OSError:
                            pass
                    self.store.save_hash_index()
                finished_at = time.perf_counter()
                self.sync._info(
                    f"[Gallery] 移动 {len(items)} 张图片：本地核对 {local_checked_at-start:.2f}s，"
                    f"远端核对 {remote_checked_at-local_checked_at:.2f}s，"
                    f"提交及整理 {finished_at-remote_checked_at:.2f}s，总计 {finished_at-start:.2f}s"
                )
                return {"ok": True, "moved": len(items), "remote": remote_mode}
        finally:
            self.sync.sync_lock.release()
