from __future__ import annotations

from pathlib import Path
from unittest.mock import Mock

from gallery_remote import GalleryRemote
from gallery_safety import RenameStep, git_blob_sha
from gallery_store import GalleryStore
from gallery_sync import GallerySync


MANIFEST_PATH = "gallery/gallery_index.json"
MANIFEST_ALGORITHM = "dhash64-nn-white-v1"


def _sync(tmp_path, *, enabled=True):
    root = tmp_path / "gallery"
    root.mkdir(parents=True)
    config = {"git_platform": "github"}
    store = GalleryStore(tmp_path, root, image_suffixes={".png"})
    remote = GalleryRemote(config)
    sync = GallerySync(store, remote, config, image_suffixes={".png"})
    sync.set_sync_enabled(enabled)
    sync.ensure_perceptual_index = Mock()
    sync.manifest_path = MANIFEST_PATH
    sync.manifest_algorithm = MANIFEST_ALGORITHM
    return sync, store, remote


def _remote_tree(content: bytes, *, path="gallery/airi/2.png"):
    return [
        {"path": "gallery", "type": "tree", "mode": "040000", "sha": "gallery-tree"},
        {"path": "gallery/airi", "type": "tree", "mode": "040000", "sha": "airi-tree"},
        {"path": path, "type": "blob", "mode": "100644", "sha": git_blob_sha(content)},
    ]


def _write_image(store: GalleryStore, path: str, content: bytes) -> Path:
    target = store.gallery_root.parent / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return target


def test_commit_github_renumber_rejects_head_change_before_tree_mutation(tmp_path):
    sync, _, remote = _sync(tmp_path)
    plan = (RenameStep("gallery/airi/2.png", "gallery/airi/1.png"),)
    tree = _remote_tree(b"image")
    remote.get_head_commit_and_tree = Mock(return_value=("other-head", "other-tree"))
    remote.create_github_blob = Mock()
    remote.apply_category_tree_delta = Mock()

    result = sync.commit_github_renumber(
        plan,
        tree,
        b"manifest",
        expected_head_sha="expected-head",
        base_tree_sha="base-tree",
    )

    assert result["ok"] is False
    assert result["stage"] == "head_changed"
    remote.create_github_blob.assert_not_called()
    remote.apply_category_tree_delta.assert_not_called()


def test_commit_github_renumber_uses_category_delta_manifest_and_one_final_ref_move(tmp_path):
    sync, _, remote = _sync(tmp_path)
    plan = (RenameStep("gallery/airi/2.png", "gallery/airi/1.png"),)
    tree = _remote_tree(b"image")
    remote.get_head_commit_and_tree = Mock(
        side_effect=[("expected-head", "base-tree"), ("expected-head", "base-tree")]
    )
    remote.create_github_blob = Mock(return_value="manifest-blob")

    def apply_delta(category, base_tree_sha, deletes, upserts):
        assert sync.mutation_lock._is_owned()
        assert category == "airi"
        assert base_tree_sha == "airi-tree"
        assert deletes == ({"path": "2.png", "mode": "100644", "type": "blob", "sha": None},)
        assert upserts == ({"path": "1.png", "mode": "100644", "type": "blob", "sha": git_blob_sha(b"image")},)
        return "airi-final-tree"

    remote.apply_category_tree_delta = Mock(side_effect=apply_delta)
    remote.create_github_tree = Mock(side_effect=["gallery-final-tree", "root-final-tree"])
    remote.create_github_commit = Mock(return_value="renumber-commit")
    remote.update_github_ref = Mock(return_value=True)

    result = sync.commit_github_renumber(
        plan,
        tree,
        b"manifest",
        expected_head_sha="expected-head",
        base_tree_sha="base-tree",
    )

    assert result == {"ok": True, "stage": "complete", "commit_sha": "renumber-commit"}
    remote.create_github_blob.assert_called_once_with(b"manifest")
    gallery_call, root_call = remote.create_github_tree.call_args_list
    assert gallery_call.args[0] == "gallery-tree"
    assert {entry["path"] for entry in gallery_call.args[1]} == {"airi", "gallery_index.json"}
    assert root_call.args == (
        "base-tree",
        [{"path": "gallery", "mode": "040000", "type": "tree", "sha": "gallery-final-tree"}],
    )
    remote.create_github_commit.assert_called_once_with(
        "Renumber 1 gallery images",
        "root-final-tree",
        "expected-head",
    )
    remote.update_github_ref.assert_called_once_with("renumber-commit")


def test_commit_github_renumber_fails_closed_if_head_changes_after_commit(tmp_path):
    sync, _, remote = _sync(tmp_path)
    plan = (RenameStep("gallery/airi/2.png", "gallery/airi/1.png"),)
    tree = _remote_tree(b"image")
    remote.get_head_commit_and_tree = Mock(
        side_effect=[("expected-head", "base-tree"), ("new-head", "new-tree")]
    )
    remote.create_github_blob = Mock(return_value="manifest-blob")
    remote.apply_category_tree_delta = Mock(return_value="airi-final-tree")
    remote.create_github_tree = Mock(side_effect=["gallery-final-tree", "root-final-tree"])
    remote.create_github_commit = Mock(return_value="renumber-commit")
    remote.update_github_ref = Mock()

    result = sync.commit_github_renumber(
        plan,
        tree,
        b"manifest",
        expected_head_sha="expected-head",
        base_tree_sha="base-tree",
    )

    assert result["ok"] is False
    assert result["stage"] == "head_changed"
    remote.update_github_ref.assert_not_called()


def test_commit_github_renumber_never_retries_rejected_or_uncertain_ref_update(tmp_path):
    for outcome in ("rejected", "uncertain"):
        sync, _, remote = _sync(tmp_path / outcome)
        plan = (RenameStep("gallery/airi/2.png", "gallery/airi/1.png"),)
        tree = _remote_tree(b"image")
        remote.get_head_commit_and_tree = Mock(
            side_effect=[("expected-head", "base-tree"), ("expected-head", "base-tree")]
        )
        remote.create_github_blob = Mock(return_value="manifest-blob")
        remote.apply_category_tree_delta = Mock(return_value="airi-final-tree")
        remote.create_github_tree = Mock(side_effect=["gallery-final-tree", "root-final-tree"])
        remote.create_github_commit = Mock(return_value="renumber-commit")

        def reject_ref(commit_sha, outcome=outcome):
            remote.ref_update_outcome = outcome
            return False

        remote.update_github_ref = Mock(side_effect=reject_ref)

        result = sync.commit_github_renumber(
            plan,
            tree,
            b"manifest",
            expected_head_sha="expected-head",
            base_tree_sha="base-tree",
        )

        assert result["ok"] is False
        assert result["stage"] == "ref_update"
        assert remote.create_github_commit.call_count == 1
        assert remote.update_github_ref.call_count == 1
        assert remote.get_head_commit_and_tree.call_count == 2


def test_renumber_local_only_finishes_and_remaps_hash_index(tmp_path):
    sync, store, _ = _sync(tmp_path, enabled=False)
    source = _write_image(store, "gallery/airi/2.png", b"image")
    store.hash_index["gallery/airi/2.png"] = {
        "hash": "digest",
        "category": "airi",
        "perceptual_hash": "0011223344556677",
    }
    store.hash_index_dirty = True

    result = sync.renumber_gallery_consistently()

    target = store.gallery_root / "airi" / "1.png"
    assert result == {"ok": True, "renamed": 1, "total": 1, "remote": False}
    assert source.exists() is False
    assert target.read_bytes() == b"image"
    assert "gallery/airi/2.png" not in store.hash_index
    assert "gallery/airi/1.png" in store.hash_index


def test_renumber_remote_path_mismatch_fails_before_local_staging(tmp_path):
    sync, store, remote = _sync(tmp_path)
    source = _write_image(store, "gallery/airi/2.png", b"image")
    remote.get_head_commit_and_tree = Mock(return_value=("expected-head", "base-tree"))
    remote.list_tree_at = Mock(return_value=_remote_tree(b"other", path="gallery/airi/3.png"))
    sync.commit_github_renumber = Mock()

    result = sync.renumber_gallery_consistently()

    assert result["ok"] is False
    assert "本地与 GitHub 图片集合尚未一致" in result["error"]
    assert source.read_bytes() == b"image"
    sync.commit_github_renumber.assert_not_called()


def test_renumber_remote_failure_rolls_back_local_temp_names(tmp_path):
    sync, store, remote = _sync(tmp_path)
    source = _write_image(store, "gallery/airi/2.png", b"image")
    store.hash_index["gallery/airi/2.png"] = {
        "hash": "digest",
        "category": "airi",
        "perceptual_hash": "0011223344556677",
    }
    tree = _remote_tree(b"image")
    remote.get_head_commit_and_tree = Mock(
        side_effect=[("expected-head", "base-tree"), ("expected-head", "base-tree")]
    )
    remote.list_tree_at = Mock(return_value=tree)

    def fail_remote(*args, **kwargs):
        assert source.exists() is False
        assert (store.gallery_root / "airi" / "1.png").exists() is False
        return {"ok": False, "stage": "ref_update", "error": "ref rejected"}

    sync.commit_github_renumber = Mock(side_effect=fail_remote)

    result = sync.renumber_gallery_consistently()

    assert result["ok"] is False
    assert "本地临时改名已回滚" in result["error"]
    assert source.read_bytes() == b"image"
    assert (store.gallery_root / "airi" / "1.png").exists() is False


def test_renumber_remote_success_finishes_local_only_after_remote_commit(tmp_path):
    sync, store, remote = _sync(tmp_path)
    source = _write_image(store, "gallery/airi/2.png", b"image")
    store.hash_index["gallery/airi/2.png"] = {
        "hash": "digest",
        "category": "airi",
        "perceptual_hash": "0011223344556677",
    }
    tree = _remote_tree(b"image")
    remote.get_head_commit_and_tree = Mock(
        side_effect=[("expected-head", "base-tree"), ("expected-head", "base-tree")]
    )
    remote.list_tree_at = Mock(return_value=tree)

    def commit_remote(plan, remote_tree, manifest_payload, **kwargs):
        assert source.exists() is False
        assert (store.gallery_root / "airi" / "1.png").exists() is False
        assert b"gallery/airi/1.png" in manifest_payload
        assert b"gallery/airi/2.png" not in manifest_payload
        assert kwargs == {
            "expected_head_sha": "expected-head",
            "base_tree_sha": "base-tree",
        }
        return {"ok": True, "stage": "complete", "commit_sha": "renumber-commit"}

    sync.commit_github_renumber = Mock(side_effect=commit_remote)

    result = sync.renumber_gallery_consistently()

    target = store.gallery_root / "airi" / "1.png"
    assert result == {"ok": True, "renamed": 1, "total": 1, "remote": True}
    assert target.read_bytes() == b"image"
    assert source.exists() is False
    assert "gallery/airi/1.png" in store.hash_index
    assert "gallery/airi/2.png" not in store.hash_index
    assert remote.sha_cache["gallery/airi/1.png"] == git_blob_sha(b"image")


def _duplicate_fixture(tmp_path, *, enabled=True):
    import json

    sync, store, remote = _sync(tmp_path, enabled=enabled)
    contents = {
        "gallery/a/3.png": b"keep",
        "gallery/b/003.png": b"move",
        "gallery/c/9.png": b"unaffected",
        "gallery/c/named.png": b"named",
    }
    for path, content in contents.items():
        _write_image(store, path, content)
        store.hash_index[path] = {"hash": content.hex(), "category": path.split("/")[1]}
    manifest = {
        "version": 1, "algorithm": MANIFEST_ALGORITHM, "custom": {"preserved": True},
        "files": {p: {"perceptual_hash": "0011223344556677", "extra": p} for p in contents},
    }
    raw_manifest = json.dumps(manifest).encode()
    tree = [
        {"path": p, "type": "blob", "mode": "100644", "sha": git_blob_sha(c)}
        for p, c in contents.items()
    ] + [
        {"path": MANIFEST_PATH, "type": "blob", "mode": "100644", "sha": git_blob_sha(raw_manifest)}
    ]
    remote.get_head_commit_and_tree = Mock(return_value=("head", "tree"))
    remote.list_tree_at = Mock(return_value=tree)
    remote.get_github_blob = Mock(return_value=raw_manifest)
    remote.create_github_blob = Mock(return_value="manifest-new")
    remote.create_github_tree = Mock(return_value="tree-new")
    remote.create_github_commit = Mock(return_value="commit-new")
    remote.get_github_head_sha = Mock(return_value="head")
    remote.update_github_ref = Mock(return_value=True)
    return sync, store, remote, tree, manifest


def test_duplicate_repair_preserves_all_other_ids_and_reuses_remote_blob(tmp_path):
    import json

    sync, store, remote, tree, manifest = _duplicate_fixture(tmp_path)
    # Unrelated same-path content conflict must not block targeted repair.
    _write_image(store, "gallery/c/9.png", b"local version")
    result = sync.repair_duplicate_numbers()
    assert result["ok"] and result["renamed"] == 1
    assert result["mapping"] == [("gallery/b/003.png", "gallery/b/10.png")]
    assert (store.gallery_root / "a/3.png").read_bytes() == b"keep"
    assert (store.gallery_root / "b/10.png").read_bytes() == b"move"
    assert not (store.gallery_root / "b/003.png").exists()
    assert (store.gallery_root / "c/9.png").read_bytes() == b"local version"
    assert (store.gallery_root / "c/named.png").read_bytes() == b"named"
    assert "gallery/b/10.png" in store.hash_index
    assert "gallery/b/003.png" not in store.hash_index
    sync.ensure_perceptual_index.assert_not_called()
    remote.create_github_tree.assert_called_once()
    base, changes = remote.create_github_tree.call_args.args
    assert base == "tree"
    assert {e["path"]: e["sha"] for e in changes} == {
        "gallery/b/003.png": None, "gallery/b/10.png": git_blob_sha(b"move"),
        MANIFEST_PATH: "manifest-new",
    }
    expected = manifest["files"].pop("gallery/b/003.png")
    manifest["files"]["gallery/b/10.png"] = expected
    assert json.loads(remote.create_github_blob.call_args.args[0]) == manifest
    remote.update_github_ref.assert_called_once_with("commit-new")


def test_duplicate_repair_local_only_and_idempotent(tmp_path):
    sync, store, remote, _, _ = _duplicate_fixture(tmp_path, enabled=False)
    assert sync.repair_duplicate_numbers()["renamed"] == 1
    assert sync.repair_duplicate_numbers()["renamed"] == 0
    assert (store.gallery_root / "b/10.png").read_bytes() == b"move"
    remote.get_head_commit_and_tree.assert_not_called()
    sync.ensure_perceptual_index.assert_not_called()


def test_duplicate_repair_refuses_changed_source_or_missing_path(tmp_path):
    for case in ("content", "path"):
        sync, store, remote, tree, _ = _duplicate_fixture(tmp_path / case)
        if case == "content":
            _write_image(store, "gallery/b/003.png", b"local changed")
        else:
            tree.pop(2)
        assert not sync.repair_duplicate_numbers()["ok"]
        assert (store.gallery_root / "b/003.png").exists()
        assert not (store.gallery_root / "b/10.png").exists()
        remote.create_github_blob.assert_not_called()
        remote.update_github_ref.assert_not_called()


def test_duplicate_repair_tree_failure_and_ref_rejection_do_not_rename(tmp_path):
    for case in ("tree", "ref", "head"):
        sync, store, remote, _, _ = _duplicate_fixture(tmp_path / case)
        if case == "tree":
            remote.create_github_tree.return_value = None
        elif case == "ref":
            remote.update_github_ref.return_value = False
        else:
            remote.get_github_head_sha.return_value = "changed"
        assert not sync.repair_duplicate_numbers()["ok"]
        assert (store.gallery_root / "b/003.png").read_bytes() == b"move"
        assert not (store.gallery_root / "b/10.png").exists()
        assert not list(store.gallery_root.rglob(".airi-renumber-*"))


def test_duplicate_repair_uncertain_ref_verifies_commit(tmp_path):
    sync, store, remote, _, _ = _duplicate_fixture(tmp_path)
    remote.get_github_head_sha.side_effect = ["head", "commit-new"]
    def uncertain(_):
        remote.ref_update_outcome = "uncertain"
        return False
    remote.update_github_ref.side_effect = uncertain
    assert sync.repair_duplicate_numbers()["ok"]
    assert (store.gallery_root / "b/10.png").read_bytes() == b"move"
    remote.update_github_ref.assert_called_once()


def test_duplicate_repair_busy_or_remote_target_directory(tmp_path):
    sync, store, remote, tree, _ = _duplicate_fixture(tmp_path)
    sync.sync_lock.acquire()
    try:
        assert not sync.repair_duplicate_numbers()["ok"]
    finally:
        sync.sync_lock.release()
    remote.get_head_commit_and_tree.assert_not_called()
    tree.append({"path": "gallery/b/10.png", "type": "tree", "mode": "040000", "sha": "occupied"})
    assert not sync.repair_duplicate_numbers()["ok"]
    remote.create_github_blob.assert_not_called()
    assert (store.gallery_root / "b/003.png").exists()
