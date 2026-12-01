from __future__ import annotations

import base64
import binascii
import hashlib
import inspect
import re
import warnings
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
from collections.abc import Callable, Iterable, Mapping


HASH_INDEX_VERSION: int = 3


def is_remote_gallery_image_path(
    git_path: str, supported_suffixes: set[str]
) -> bool:
    """Classify Git tree gallery images using platform-independent POSIX semantics."""
    if "\\" in git_path:
        return False
    path = PurePosixPath(git_path)
    parts = path.parts
    return (
        len(parts) >= 3
        and parts[0] == "gallery"
        and ".." not in parts
        and path.suffix.lower() in supported_suffixes
    )


_QQ_MARKETFACE_EMOJI_ID_RE = re.compile(r"^[0-9a-fA-F]{32}$")


def extract_onebot_quoted_image_refs(payload: object) -> list[str]:
    """保留 OneBot 原消息里的图片多候选引用，兼容 NapCat QQ 商城表情。"""
    if not isinstance(payload, Mapping):
        return []

    data = payload.get("data")
    if not isinstance(data, Mapping):
        data = payload
    segments = data.get("message") or data.get("messages")
    if not isinstance(segments, list):
        return []

    refs: list[str] = []
    seen: set[str] = set()

    def append_ref(value: object) -> None:
        if not isinstance(value, str):
            return
        cleaned = value.strip()
        if not cleaned or cleaned in seen:
            return
        seen.add(cleaned)
        refs.append(cleaned)

    for segment in segments:
        if not isinstance(segment, Mapping):
            continue
        segment_type = str(segment.get("type") or "").strip().lower()
        segment_data = segment.get("data")
        if not isinstance(segment_data, Mapping):
            continue
        if segment_type not in {"image", "mface", "marketface", "market_face"}:
            continue

        for key in ("url", "file", "path", "file_id"):
            append_ref(segment_data.get(key))

        emoji_id = segment_data.get("emoji_id") or segment_data.get("emojiId")
        if isinstance(emoji_id, str):
            emoji_id = emoji_id.strip()
            if _QQ_MARKETFACE_EMOJI_ID_RE.fullmatch(emoji_id):
                directory = emoji_id[:2]
                append_ref(
                    "https://gxh.vip.qq.com/club/item/parcel/item/"
                    f"{directory}/{emoji_id}/raw300.gif"
                )

    return refs


@dataclass(frozen=True)
class RemoteDeleteCandidate:
    path: str
    sha: str


@dataclass(frozen=True)
class RemoteDeleteReport:
    candidates: tuple[RemoteDeleteCandidate, ...]
    unverified: int = 0
    changed: int = 0


@dataclass(frozen=True)
class RemoteDeletePresentation:
    cache_items: tuple[dict[str, str], ...]
    message: str


@dataclass(frozen=True)
class UploadDedupDecision:
    allowed: bool
    content_hash: str
    blob_sha: str
    local_duplicate: bool = False
    remote_duplicate: bool = False
    remote_checked: bool = True
    reason: str = "clean"


@dataclass(frozen=True)
class ImageFingerprint:
    content_hash: str
    blob_sha: str
    perceptual_hash: str


@dataclass(frozen=True)
class ValidatedImagePayload:
    content: bytes
    extension: str
    format_name: str
    width: int
    height: int


class UploadPayloadTooLarge(ValueError):
    """Raised when an upload exceeds an explicit byte/count/pixel limit."""


_IMAGE_FORMAT_EXTENSIONS = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "GIF": ".gif",
    "WEBP": ".webp",
    "BMP": ".bmp",
    "TIFF": ".tiff",
}


def validate_image_payload(
    content: bytes,
    *,
    max_bytes: int = 50 * 1024 * 1024,
    max_pixels: int = 80_000_000,
) -> ValidatedImagePayload:
    """Validate image bytes and derive the canonical extension from content."""
    if not isinstance(content, (bytes, bytearray)):
        raise ValueError("图片数据无效")
    data = bytes(content)
    if not data:
        raise ValueError("图片数据为空")
    if len(data) > max_bytes:
        raise UploadPayloadTooLarge("单张图片超过大小限制")

    try:
        from PIL import Image as PILImage

        with warnings.catch_warnings():
            warnings.simplefilter("error", PILImage.DecompressionBombWarning)
            with PILImage.open(BytesIO(data)) as image:
                format_name = str(image.format or "").upper()
                width, height = (int(image.size[0]), int(image.size[1]))
                if width <= 0 or height <= 0:
                    raise ValueError("图片尺寸无效")
                if width * height > max_pixels:
                    raise UploadPayloadTooLarge("图片像素超过限制")
                if format_name not in _IMAGE_FORMAT_EXTENSIONS:
                    raise ValueError("不支持的图片格式")
                image.verify()
    except UploadPayloadTooLarge:
        raise
    except ValueError:
        raise
    except Exception as exc:
        # Pillow also raises its decompression-bomb error through this path.
        if exc.__class__.__name__ in {"DecompressionBombError", "DecompressionBombWarning"}:
            raise UploadPayloadTooLarge("图片像素超过限制") from exc
        raise ValueError("图片内容无法解析") from exc

    return ValidatedImagePayload(
        content=data,
        extension=_IMAGE_FORMAT_EXTENSIONS[format_name],
        format_name=format_name,
        width=width,
        height=height,
    )



def compress_large_upload_image(
    content: bytes,
    *,
    threshold_bytes: int = 20 * 1024 * 1024,
    target_bytes: int = 10 * 1024 * 1024,
    max_pixels: int = 80_000_000,
) -> tuple[bytes, bool]:
    """Compress large static chat-upload images toward 10 MiB without touching files at or below 20 MiB.

    JPEGs stay JPEG. Other supported static formats are encoded as WebP, preserving
    alpha when present. Animated images and images beyond the pixel safety limit are
    left untouched so the regular validator can reject them rather than silently
    flattening animation or bypassing the pixel limit.
    """
    data = bytes(content)
    if len(data) <= max(0, int(threshold_bytes)) or not data:
        return data, False

    target = max(1, int(target_bytes))
    try:
        from PIL import Image as PILImage, ImageOps

        with warnings.catch_warnings():
            warnings.simplefilter("error", PILImage.DecompressionBombWarning)
            with PILImage.open(BytesIO(data)) as opened:
                format_name = str(opened.format or "").upper()
                width, height = (int(opened.size[0]), int(opened.size[1]))
                if (
                    format_name not in _IMAGE_FORMAT_EXTENSIONS
                    or width <= 0
                    or height <= 0
                    or width * height > max_pixels
                    or int(getattr(opened, "n_frames", 1)) > 1
                ):
                    return data, False

                image = ImageOps.exif_transpose(opened)
                image.load()
                has_alpha = "A" in image.getbands() or "transparency" in image.info
                output_format = "JPEG" if format_name == "JPEG" else "WEBP"
                working = image.convert("RGBA" if has_alpha else "RGB")
                best = data

                for attempt in range(7):
                    qualities = (88, 78, 68, 58) if attempt == 0 else (82, 70, 58)
                    for quality in qualities:
                        stream = BytesIO()
                        options = {"quality": quality, "method": 6}
                        if output_format == "JPEG":
                            options.update({"optimize": True, "progressive": True})
                        working.save(stream, format=output_format, **options)
                        candidate = stream.getvalue()
                        if len(candidate) < len(best):
                            best = candidate
                        if len(candidate) <= target:
                            return candidate, candidate != data

                    if attempt == 6 or max(working.size) <= 256:
                        break
                    best_size = max(1, len(best))
                    scale = min(0.9, max(0.45, (target / best_size) ** 0.5 * 0.92))
                    new_size = (
                        max(1, int(working.width * scale)),
                        max(1, int(working.height * scale)),
                    )
                    if new_size == working.size:
                        break
                    working = working.resize(new_size, PILImage.Resampling.LANCZOS)

                if len(best) < len(data) and len(best) <= 50 * 1024 * 1024:
                    return best, True
    except Exception:
        # Preserve the normal validation/error path if Pillow cannot safely decode
        # or encode this image; never turn a compression error into an upload bypass.
        return data, False

    return data, False

def decode_upload_image_batch(
    images: object,
    *,
    max_count: int = 100,
    max_image_bytes: int = 50 * 1024 * 1024,
    max_request_bytes: int = 100 * 1024 * 1024,
    max_pixels: int = 80_000_000,
) -> list[tuple[str, ValidatedImagePayload]]:
    """Strictly decode one Web upload batch before storage or remote work."""
    if not isinstance(images, list) or not images:
        raise ValueError("请选择要上传的图片")
    if len(images) > max_count:
        raise UploadPayloadTooLarge("单次上传图片数量超过限制")

    decoded: list[tuple[str, ValidatedImagePayload]] = []
    total_bytes = 0
    for item in images:
        if not isinstance(item, Mapping):
            raise ValueError("图片条目格式无效")
        name = str(item.get("name", "")).strip()
        encoded = item.get("data")
        if not name or not isinstance(encoded, str) or not encoded.strip():
            raise ValueError("图片名称或数据为空")

        payload = encoded.strip()
        if payload.lower().startswith("data:"):
            if "," not in payload:
                raise ValueError("图片 base64 数据无效")
            metadata, payload = payload.split(",", 1)
            if ";base64" not in metadata.lower():
                raise ValueError("图片 base64 数据无效")
        try:
            content = base64.b64decode(payload, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("图片 base64 数据无效") from exc

        total_bytes += len(content)
        if total_bytes > max_request_bytes:
            raise UploadPayloadTooLarge("单次上传总大小超过限制")
        validated = validate_image_payload(
            content,
            max_bytes=max_image_bytes,
            max_pixels=max_pixels,
        )
        decoded.append((name, validated))
    return decoded


@dataclass(frozen=True)
class IndexedImage:
    path: str
    content_hash: str = ""
    blob_sha: str = ""
    perceptual_hash: str = ""

    @property
    def number(self) -> int | None:
        path = _safe_gallery_relative_path(self.path)
        if path is None or len(path.parts) != 3 or not path.stem.isdigit():
            return None
        return int(path.stem)


@dataclass(frozen=True)
class UploadMatch:
    path: str
    number: int | None
    similarity: float
    distance: int


@dataclass(frozen=True)
class IndexedUploadDecision:
    allowed: bool
    reason: str
    fingerprint: ImageFingerprint
    exact_match: UploadMatch | None = None
    similar_matches: tuple[UploadMatch, ...] = ()
    remote_checked: bool = True


@dataclass(frozen=True)
class RenameStep:
    source: str
    target: str


@dataclass(frozen=True)
class GalleryPathDifference:
    local_only: tuple[str, ...]
    remote_only: tuple[str, ...]

    @property
    def is_clean(self) -> bool:
        return not self.local_only and not self.remote_only


def classify_github_http_failure(
    status: int,
    headers: Mapping[str, object],
    body: object,
) -> str:
    """Classify GitHub failures without confusing throttling with bad auth."""
    if status == 0:
        return "transport"
    if status == 401:
        return "auth"
    if status == 429:
        return "rate_limit"
    if status == 403:
        normalized_headers = {
            str(key).strip().lower(): str(value).strip()
            for key, value in (headers or {}).items()
        }
        message = ""
        if isinstance(body, Mapping):
            message = str(body.get("message", "")).strip().lower()
        if (
            normalized_headers.get("x-ratelimit-remaining") == "0"
            or bool(normalized_headers.get("retry-after"))
            or "rate limit" in message
            or "abuse detection" in message
        ):
            return "rate_limit"
        return "permission"
    if status in {409, 422}:
        return "conflict"
    return "other"


def compare_gallery_paths(
    local_paths: Iterable[str], remote_paths: Iterable[str]
) -> GalleryPathDifference:
    """Compare exact repository-relative gallery image paths on both sides."""
    local = {str(path).replace("\\", "/") for path in local_paths if str(path).strip()}
    remote = {str(path).replace("\\", "/") for path in remote_paths if str(path).strip()}
    return GalleryPathDifference(
        local_only=tuple(sorted(local - remote)),
        remote_only=tuple(sorted(remote - local)),
    )


def hamming_distance_hex(left: str, right: str) -> int:
    """Return the bit distance between two equal-width hexadecimal hashes."""
    left = str(left).strip().lower()
    right = str(right).strip().lower()
    if len(left) != len(right) or not left or len(left) != 16:
        raise ValueError("perceptual hashes must be 16 hexadecimal characters")
    try:
        return (int(left, 16) ^ int(right, 16)).bit_count()
    except ValueError as exc:
        raise ValueError("perceptual hashes must be hexadecimal") from exc


def perceptual_hash_from_bytes(content: bytes) -> str:
    """Compute one deterministic 64-bit dHash from decoded pixels.

    Nearest-neighbour resize and a white alpha background are intentional so the
    browser implementation can produce the same fingerprint without depending on
    platform-specific interpolation.
    """
    from io import BytesIO
    from PIL import Image, ImageOps

    with Image.open(BytesIO(content)) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGBA")
        background = Image.new("RGBA", image.size, (255, 255, 255, 255))
        background.alpha_composite(image)
        small = background.convert("RGB").resize((9, 8), Image.Resampling.NEAREST)
        pixels = list(small.getdata())

    bits = 0
    for y in range(8):
        row = pixels[y * 9 : (y + 1) * 9]
        grays = [(299 * r + 587 * g + 114 * b) // 1000 for r, g, b in row]
        for x in range(8):
            bits = (bits << 1) | int(grays[x] > grays[x + 1])
    return f"{bits:016x}"


def compute_image_fingerprint(content: bytes) -> ImageFingerprint:
    """Compute each upload fingerprint exactly once for downstream checks."""
    return ImageFingerprint(
        content_hash=hashlib.sha256(content).hexdigest(),
        blob_sha=git_blob_sha(content),
        perceptual_hash=perceptual_hash_from_bytes(content),
    )


def _match_from_record(record: IndexedImage, *, distance: int) -> UploadMatch:
    return UploadMatch(
        path=record.path,
        number=record.number,
        similarity=max(0.0, 1.0 - distance / 64.0),
        distance=distance,
    )


def _merge_indexed_records(
    local_records: Iterable[IndexedImage],
    remote_records: Iterable[IndexedImage],
) -> tuple[IndexedImage, ...]:
    merged: dict[str, IndexedImage] = {}
    for record in (*tuple(local_records), *tuple(remote_records)):
        previous = merged.get(record.path)
        if previous is None:
            merged[record.path] = record
            continue
        merged[record.path] = IndexedImage(
            path=record.path,
            content_hash=record.content_hash or previous.content_hash,
            blob_sha=record.blob_sha or previous.blob_sha,
            perceptual_hash=record.perceptual_hash or previous.perceptual_hash,
        )
    return tuple(merged.values())


def evaluate_indexed_upload(
    fingerprint: ImageFingerprint,
    *,
    local_records: Iterable[IndexedImage],
    remote_records: Iterable[IndexedImage],
    remote_checked: bool,
    perceptual_max_distance: int = 6,
    force_similar: bool = False,
    similar_limit: int = 3,
) -> IndexedUploadDecision:
    """Evaluate one precomputed fingerprint against local and remote indexes.

    Exact duplicates are never bypassable. Perceptual matches can be explicitly
    forced by the caller, while an unavailable required remote state fails closed.
    """
    records = _merge_indexed_records(local_records, remote_records)
    exact: IndexedImage | None = None
    for record in records:
        if record.content_hash and record.content_hash == fingerprint.content_hash:
            exact = record
            break
        if record.blob_sha and record.blob_sha == fingerprint.blob_sha:
            exact = record
            break
    if exact is not None:
        return IndexedUploadDecision(
            allowed=False,
            reason="exact_duplicate",
            fingerprint=fingerprint,
            exact_match=_match_from_record(exact, distance=0),
            remote_checked=remote_checked,
        )

    if not remote_checked:
        return IndexedUploadDecision(
            allowed=False,
            reason="remote_unavailable",
            fingerprint=fingerprint,
            remote_checked=False,
        )

    candidates: list[UploadMatch] = []
    for record in records:
        if not record.perceptual_hash:
            continue
        try:
            distance = hamming_distance_hex(
                fingerprint.perceptual_hash, record.perceptual_hash
            )
        except ValueError:
            continue
        if distance <= perceptual_max_distance:
            candidates.append(_match_from_record(record, distance=distance))
    candidates.sort(
        key=lambda match: (
            match.distance,
            match.number if match.number is not None else 2**63,
            match.path,
        )
    )
    matches = tuple(candidates[: max(0, similar_limit)])
    if matches and not force_similar:
        return IndexedUploadDecision(
            allowed=False,
            reason="similar",
            fingerprint=fingerprint,
            similar_matches=matches,
            remote_checked=True,
        )
    return IndexedUploadDecision(
        allowed=True,
        reason="forced_similar" if matches else "clean",
        fingerprint=fingerprint,
        similar_matches=matches,
        remote_checked=True,
    )


def indexed_images_from_hash_index(
    hash_index: Mapping[str, object],
) -> tuple[IndexedImage, ...]:
    records: list[IndexedImage] = []
    for path, raw in hash_index.items():
        if not isinstance(raw, Mapping):
            continue
        records.append(
            IndexedImage(
                path=str(path),
                content_hash=str(raw.get("hash", "")).strip(),
                blob_sha=str(raw.get("git_blob_sha", "")).strip(),
                perceptual_hash=str(raw.get("perceptual_hash", "")).strip(),
            )
        )
    return tuple(records)


def normalize_perceptual_manifest(payload: object) -> dict[str, str]:
    if not isinstance(payload, Mapping):
        return {}
    files = payload.get("files", {})
    if not isinstance(files, Mapping):
        return {}
    normalized: dict[str, str] = {}
    for path, raw in files.items():
        if not isinstance(raw, Mapping):
            continue
        phash = str(raw.get("perceptual_hash", "")).strip().lower()
        if len(phash) != 16:
            continue
        try:
            int(phash, 16)
        except ValueError:
            continue
        normalized[str(path)] = phash
    return normalized


def indexed_images_from_remote_tree(
    tree: Iterable[Mapping[str, object]],
    perceptual_manifest: Mapping[str, str],
    supported_suffixes: set[str],
) -> tuple[IndexedImage, ...]:
    records: list[IndexedImage] = []
    for entry in tree:
        raw_path = entry.get("path")
        if not isinstance(raw_path, str):
            continue
        path = _safe_gallery_relative_path(raw_path)
        if (
            path is None
            or len(path.parts) != 3
            or path.suffix.lower() not in supported_suffixes
        ):
            continue
        records.append(
            IndexedImage(
                path=raw_path,
                blob_sha=str(entry.get("sha", "")).strip(),
                perceptual_hash=str(perceptual_manifest.get(raw_path, "")).strip(),
            )
        )
    return tuple(records)


def build_duplicate_renumber_plan(
    paths: Iterable[str], supported_suffixes: set[str]
) -> tuple[RenameStep, ...]:
    """Keep the first path for each numeric ID; allocate above the current maximum."""
    groups: dict[int, list[PurePosixPath]] = {}
    for raw in sorted(set(paths)):
        path = _safe_gallery_relative_path(raw)
        if (
            path is None
            or len(path.parts) != 3
            or path.suffix.lower() not in supported_suffixes
            or not path.stem.isdecimal()
        ):
            continue
        groups.setdefault(int(path.stem), []).append(path)
    next_id = max(groups, default=0) + 1
    steps = []
    for number in sorted(groups):
        for path in groups[number][1:]:
            steps.append(RenameStep(
                path.as_posix(), (path.parent / f"{next_id}{path.suffix}").as_posix()
            ))
            next_id += 1
    return tuple(steps)


def build_global_renumber_plan(
    paths: Iterable[str], supported_suffixes: set[str]
) -> tuple[RenameStep, ...]:
    """Build one deterministic global 1..N mapping shared by local and remote."""
    accepted: list[PurePosixPath] = []
    for raw in paths:
        path = _safe_gallery_relative_path(str(raw))
        if (
            path is None
            or len(path.parts) != 3
            or path.suffix.lower() not in supported_suffixes
        ):
            continue
        accepted.append(path)

    def sort_key(path: PurePosixPath) -> tuple[object, ...]:
        if path.stem.isdigit():
            return (0, int(path.stem), path.as_posix())
        return (1, path.as_posix())

    accepted.sort(key=sort_key)
    return tuple(
        RenameStep(
            source=path.as_posix(),
            target=(path.parent / f"{index}{path.suffix}").as_posix(),
        )
        for index, path in enumerate(accepted, start=1)
    )


def build_renumbered_category_entries(
    tree: Iterable[Mapping[str, object]],
    plan: Iterable[RenameStep],
) -> dict[str, tuple[dict[str, str], ...]]:
    """Build compact final immediate-child trees for categories changed by renumbering.

    Each returned entry uses a filename relative to its category tree. Old image names
    are omitted entirely, so GitHub does not need one giant add/delete root-tree payload.
    Non-image direct children are preserved.
    """
    mapping: dict[str, str] = {}
    changed_categories: set[str] = set()
    for step in plan:
        source = _safe_gallery_relative_path(str(step.source))
        target = _safe_gallery_relative_path(str(step.target))
        if source is None or target is None or len(source.parts) != 3 or len(target.parts) != 3:
            raise ValueError("renumber paths must be direct gallery/category/files")
        if source.parts[1] != target.parts[1]:
            raise ValueError("renumber category must remain unchanged")
        source_key = source.as_posix()
        target_key = target.as_posix()
        mapping[source_key] = target_key
        if source_key != target_key:
            changed_categories.add(source.parts[1])

    if not changed_categories:
        return {}

    layouts: dict[str, list[dict[str, str]]] = {
        category: [] for category in changed_categories
    }
    seen_names: dict[str, set[str]] = {category: set() for category in changed_categories}
    seen_sources: set[str] = set()

    for entry in tree:
        raw_path = entry.get("path")
        if not isinstance(raw_path, str):
            continue
        path = _safe_gallery_relative_path(raw_path)
        if path is None or len(path.parts) != 3:
            continue
        category = path.parts[1]
        if category not in changed_categories:
            continue

        source_key = path.as_posix()
        target_key = mapping.get(source_key, source_key)
        target = _safe_gallery_relative_path(target_key)
        if target is None or len(target.parts) != 3 or target.parts[1] != category:
            raise ValueError("renumber category layout contains an invalid target")
        if source_key in mapping:
            seen_sources.add(source_key)

        sha = str(entry.get("sha", "")).strip()
        entry_type = str(entry.get("type", "")).strip()
        mode = str(entry.get("mode", "")).strip()
        if not sha or entry_type not in {"blob", "tree"}:
            raise ValueError(f"renumber category entry is incomplete: {source_key}")
        if not mode:
            mode = "040000" if entry_type == "tree" else "100644"

        final_name = target.parts[2]
        if final_name in seen_names[category]:
            raise ValueError(f"renumber category target collision: {category}/{final_name}")
        seen_names[category].add(final_name)
        layouts[category].append(
            {"path": final_name, "mode": mode, "type": entry_type, "sha": sha}
        )

    required_sources = {
        source
        for source in mapping
        if source.split("/", 2)[1] in changed_categories
    }
    missing = sorted(required_sources - seen_sources)
    if missing:
        raise ValueError(f"renumber category source is missing from remote tree: {missing[0]}")

    return {
        category: tuple(sorted(entries, key=lambda item: item["path"]))
        for category, entries in sorted(layouts.items())
    }


def build_category_tree_delta_entries(
    tree: Iterable[Mapping[str, object]],
    category: str,
    final_entries: Iterable[Mapping[str, object]],
) -> tuple[tuple[dict[str, object], ...], tuple[dict[str, object], ...]]:
    """Return delete/upsert mutations needed to reach one category's final tree.

    Unchanged direct children are omitted so large categories can reuse their existing
    Git tree instead of being rebuilt from an empty tree.
    """
    category = str(category).strip()
    if not category or "/" in category:
        raise ValueError("category tree delta requires one direct category name")

    original: dict[str, dict[str, object]] = {}
    for entry in tree:
        raw_path = entry.get("path")
        if not isinstance(raw_path, str):
            continue
        path = _safe_gallery_relative_path(raw_path)
        if path is None or len(path.parts) != 3 or path.parts[1] != category:
            continue
        sha = str(entry.get("sha", "")).strip()
        entry_type = str(entry.get("type", "")).strip()
        mode = str(entry.get("mode", "")).strip()
        if not sha or entry_type not in {"blob", "tree"}:
            raise ValueError(f"category tree entry is incomplete: {path.as_posix()}")
        if not mode:
            mode = "040000" if entry_type == "tree" else "100644"
        original[path.parts[2]] = {
            "path": path.parts[2],
            "mode": mode,
            "type": entry_type,
            "sha": sha,
        }

    final: dict[str, dict[str, object]] = {}
    for entry in final_entries:
        name = str(entry.get("path", "")).strip()
        sha = str(entry.get("sha", "")).strip()
        entry_type = str(entry.get("type", "")).strip()
        mode = str(entry.get("mode", "")).strip()
        if not name or "/" in name or not sha or entry_type not in {"blob", "tree"}:
            raise ValueError(f"category final tree entry is incomplete: {category}/{name}")
        if not mode:
            mode = "040000" if entry_type == "tree" else "100644"
        final[name] = {"path": name, "mode": mode, "type": entry_type, "sha": sha}

    deletes: list[dict[str, object]] = []
    upserts: list[dict[str, object]] = []
    for name in sorted(set(original) | set(final)):
        before = original.get(name)
        after = final.get(name)
        if before == after:
            continue
        # Replacing an existing path only needs an upsert. Deleting it first can
        # transiently empty a category tree, which GitHub rejects with HTTP 404.
        if before is not None and after is None:
            deletes.append(
                {
                    "path": name,
                    "mode": before["mode"],
                    "type": before["type"],
                    "sha": None,
                }
            )
        if after is not None:
            upserts.append(dict(after))
    return tuple(deletes), tuple(upserts)


def _quoted_image_render_preview(content: bytes) -> tuple[tuple[int, int], bytes] | None:
    """Small colour preview for matching differently encoded copies of one QQ image.

    Do not confuse this strict *same-rendering* check with the gallery's normal
    perceptual-similarity check: two merely similar artworks must be kept.
    """
    try:
        from PIL import Image, ImageOps

        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(content)) as opened:
                if opened.width * opened.height > 80_000_000:
                    return None
                oriented = ImageOps.exif_transpose(opened)
                # Use the same matte for JPEG and transparent PNG rendering.
                rgba = oriented.convert("RGBA")
                background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                background.alpha_composite(rgba)
                rgb = background.convert("RGB")
                small = rgb.resize((48, 48), Image.Resampling.BILINEAR)
                return rgb.size, small.tobytes()
    except Exception:
        # Leave broken/unsupported images for the normal payload validator.
        return None


def _quoted_same_rendering(
    first: tuple[tuple[int, int], bytes] | None,
    second: tuple[tuple[int, int], bytes] | None,
) -> bool:
    """Match the same image in QQ's JPEG/PNG wrappers, not look-alike images."""
    if first is None or second is None or first[0] != second[0]:
        return False
    left, right = first[1], second[1]
    if len(left) != len(right) or not left:
        return False
    # An extremely low 0..255 RGB mean pixel error, measured after reducing
    # 680x453 variants to 48x48. Distinct perceptually similar images fail.
    return sum(abs(a - b) for a, b in zip(left, right)) <= len(left) * 2.0


def deduplicate_upload_candidates_by_content(
    candidates: Iterable[tuple[Path, bytes]],
    *,
    collapse_quoted_renderings: bool = False,
) -> list[tuple[Path, bytes]]:
    """Collapse repeat quoted QQ images, optionally across JPEG/PNG re-encodes.

    Visual equivalence is only enabled at QQ reply extraction. The normal
    gallery deduplication, multi-image similarity check and forced upload are
    unchanged. This also avoids accidentally uploading the same QQ image twice
    when AstrBot returns one original and one materialized PNG version.
    """
    seen_hashes: set[bytes] = set()
    unique: list[tuple[Path, bytes]] = []
    previews: list[tuple[tuple[int, int], bytes] | None] = []
    for path, content in candidates:
        digest = hashlib.sha256(content).digest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        if collapse_quoted_renderings:
            preview = _quoted_image_render_preview(content)
            if any(_quoted_same_rendering(old, preview) for old in previews):
                continue
            previews.append(preview)
        unique.append((path, content))
    return unique


def read_bool_flag(obj: object, attribute: str) -> bool:
    try:
        value = getattr(obj, attribute, False)
        if callable(value):
            value = value()
        if inspect.isawaitable(value):
            if inspect.iscoroutine(value):
                value.close()
            return False
        return bool(value)
    except Exception:
        return False


def git_blob_sha(content: bytes) -> str:
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


def evaluate_upload_dedup(
    content: bytes,
    *,
    local_hashes: Iterable[str],
    remote_blob_shas: Iterable[str],
    remote_checked: bool,
) -> UploadDedupDecision:
    """Require both local content and remote Git checks to be clean."""
    content_hash = hashlib.sha256(content).hexdigest()
    blob_sha = git_blob_sha(content)
    local_duplicate = content_hash in local_hashes
    remote_duplicate = blob_sha in remote_blob_shas

    if local_duplicate:
        reason = "local_duplicate"
    elif not remote_checked:
        reason = "remote_unavailable"
    elif remote_duplicate:
        reason = "remote_duplicate"
    else:
        reason = "clean"

    return UploadDedupDecision(
        allowed=reason == "clean",
        content_hash=content_hash,
        blob_sha=blob_sha,
        local_duplicate=local_duplicate,
        remote_duplicate=remote_duplicate,
        remote_checked=remote_checked,
        reason=reason,
    )


def collect_remote_category_blob_shas(
    tree: Iterable[Mapping[str, object]],
    category: str,
    supported_suffixes: set[str],
) -> set[str]:
    """Collect exact-content Git blob SHAs for direct images in one category."""
    shas: set[str] = set()
    for entry in tree:
        path_value = entry.get("path")
        if not isinstance(path_value, str):
            continue
        path = _safe_gallery_relative_path(path_value)
        if (
            path is None
            or len(path.parts) != 3
            or path.parts[1] != category
            or path.suffix.lower() not in supported_suffixes
        ):
            continue
        raw_sha = entry.get("sha")
        sha = raw_sha.strip() if isinstance(raw_sha, str) else ""
        if sha:
            shas.add(sha)
    return shas


def remote_gallery_max_index(
    tree: Iterable[Mapping[str, object]],
    supported_suffixes: set[str],
) -> int:
    """Return the largest direct numeric image index across remote categories."""
    maximum = 0
    for entry in tree:
        path_value = entry.get("path")
        if not isinstance(path_value, str):
            continue
        path = _safe_gallery_relative_path(path_value)
        if (
            path is None
            or len(path.parts) != 3
            or path.suffix.lower() not in supported_suffixes
            or not path.stem.isdigit()
        ):
            continue
        maximum = max(maximum, int(path.stem))
    return maximum


def remote_put_result(success: bool, remote_sha: object) -> tuple[bool, str | None]:
    if not success:
        return False, None
    if isinstance(remote_sha, str):
        normalized_sha = remote_sha.strip()
        if normalized_sha:
            return True, normalized_sha
    return True, None


def merge_hash_entry(
    previous: object,
    *,
    digest: str,
    size: int,
    mtime_ns: int,
    category: str,
    git_blob_sha: str | None = None,
    remote_sha: str | None = None,
    perceptual_hash: str | None = None,
) -> dict[str, object]:
    entry: dict[str, object] = {
        "hash": digest,
        "size": size,
        "mtime_ns": mtime_ns,
        "category": category,
    }
    unchanged = (
        isinstance(previous, Mapping)
        and previous.get("hash") == digest
        and previous.get("size") == size
        and previous.get("mtime_ns") == mtime_ns
    )
    if unchanged:
        for key in ("git_blob_sha", "remote_sha", "perceptual_hash"):
            value = previous.get(key)
            if isinstance(value, str) and value.strip():
                entry[key] = value.strip()
    for key, value in (
        ("git_blob_sha", git_blob_sha),
        ("remote_sha", remote_sha),
        ("perceptual_hash", perceptual_hash),
    ):
        if isinstance(value, str) and value.strip():
            entry[key] = value.strip()
    return entry


def normalize_hash_index(payload: object) -> dict[str, dict[str, object]]:
    if not isinstance(payload, dict):
        return {}
    raw_files = payload.get("files", {})
    if not isinstance(raw_files, dict):
        return {}
    version = payload.get("version")
    version_number = version if type(version) is int else 1
    preserve_remote = version_number in (2, HASH_INDEX_VERSION)
    preserve_perceptual = version_number == HASH_INDEX_VERSION
    normalized: dict[str, dict[str, object]] = {}
    for path, raw_entry in raw_files.items():
        if not isinstance(raw_entry, dict) or not raw_entry.get("hash"):
            continue
        entry = dict(raw_entry)
        if not preserve_remote:
            entry.pop("git_blob_sha", None)
            entry.pop("remote_sha", None)
        else:
            for key in ("git_blob_sha", "remote_sha"):
                value = str(entry.get(key, "")).strip()
                if value:
                    entry[key] = value
                else:
                    entry.pop(key, None)
        if preserve_perceptual:
            phash = str(entry.get("perceptual_hash", "")).strip().lower()
            if len(phash) == 16:
                try:
                    int(phash, 16)
                except ValueError:
                    entry.pop("perceptual_hash", None)
                else:
                    entry["perceptual_hash"] = phash
            else:
                entry.pop("perceptual_hash", None)
        else:
            entry.pop("perceptual_hash", None)
        normalized[str(path)] = entry
    return normalized


def verified_remote_sha(entry: object) -> str | None:
    if not isinstance(entry, dict):
        return None
    git_sha = str(entry.get("git_blob_sha", "")).strip()
    remote_sha = str(entry.get("remote_sha", "")).strip()
    return remote_sha if git_sha and git_sha == remote_sha else None


def matches_verified_remote_content(
    content: bytes, entry: object, *, cached_sha: str | None = None
) -> bool:
    """Only treat a local file as disposable cache when its bytes still match a proven remote blob."""
    current_sha = git_blob_sha(content)
    proven_shas = {
        sha
        for sha in (verified_remote_sha(entry), str(cached_sha or "").strip() or None)
        if sha
    }
    return current_sha in proven_shas


def should_preserve_local_sync_content(
    content: bytes, entry: object, remote_sha: str
) -> bool:
    """Return True when pull sync must preserve current local bytes."""
    current_sha = git_blob_sha(content)
    normalized_remote_sha = str(remote_sha or "").strip()
    if normalized_remote_sha and current_sha == normalized_remote_sha:
        return False
    baseline_sha = verified_remote_sha(entry)
    if baseline_sha:
        return current_sha != baseline_sha
    return True

def _safe_gallery_relative_path(git_path: str) -> PurePosixPath | None:
    if "\\" in git_path:
        return None
    raw_parts = git_path.split("/")
    if any(part in {".", ".."} or ":" in part for part in raw_parts):
        return None
    path = PurePosixPath(git_path)
    if (
        path.is_absolute()
        or len(path.parts) < 3
        or path.parts[0] != "gallery"
    ):
        return None
    return path


def resolve_gallery_local_path(root: Path, git_path: str) -> Path | None:
    path = _safe_gallery_relative_path(git_path)
    if path is None:
        return None
    try:
        resolved_root = root.resolve()
        local_path = resolved_root.joinpath(*path.parts).resolve()
        local_path.relative_to(resolved_root)
    except (OSError, RuntimeError, ValueError):
        return None
    return local_path


def _is_safe_local_component(value: str) -> bool:
    return bool(value) and value not in {".", ".."} and not any(
        marker in value for marker in ("/", "\\", ":", "\x00")
    )


def resolve_gallery_category_dir(gallery_root: Path, category: str) -> Path | None:
    if not _is_safe_local_component(category):
        return None
    try:
        resolved_root = gallery_root.resolve()
        category_path = resolved_root / category
        if category_path.is_symlink():
            return None
        resolved_category = category_path.resolve()
        if resolved_category.parent != resolved_root:
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return resolved_category


def resolve_gallery_image_path(
    gallery_root: Path, category: str, name: str
) -> Path | None:
    if not _is_safe_local_component(name):
        return None
    category_path = resolve_gallery_category_dir(gallery_root, category)
    if category_path is None:
        return None

    try:
        image_path = category_path / name
        if image_path.is_symlink():
            return None
        resolved_image = image_path.resolve()
        if resolved_image.parent != category_path:
            return None
    except (OSError, RuntimeError, ValueError):
        return None
    return image_path


def select_remote_delete_candidates(
    tree: Iterable[Mapping[str, object]],
    hash_index: Mapping[str, object],
    local_exists: Callable[[str], bool],
    supported_suffixes: set[str],
) -> RemoteDeleteReport:
    accepted: list[RemoteDeleteCandidate] = []
    unverified = 0
    changed = 0

    for remote_entry in tree:
        path_value = remote_entry.get("path")
        if not isinstance(path_value, str):
            continue
        path = _safe_gallery_relative_path(path_value)
        if (
            path is None
            or path.suffix != path.suffix.lower()
            or path.suffix not in supported_suffixes
        ):
            continue

        raw_sha = remote_entry.get("sha")
        sha = "" if raw_sha is None else str(raw_sha).strip()
        if not sha:
            continue
        raw_index_entry = hash_index.get(path_value)
        if not isinstance(raw_index_entry, Mapping):
            continue
        if local_exists(path_value):
            continue

        verified_sha = verified_remote_sha(raw_index_entry)
        if verified_sha is None:
            unverified += 1
        elif verified_sha != sha:
            changed += 1
        else:
            accepted.append(RemoteDeleteCandidate(path_value, sha))

    accepted.sort(key=lambda candidate: candidate.path)
    return RemoteDeleteReport(tuple(accepted), unverified, changed)


def present_remote_delete_report(
    report: RemoteDeleteReport,
    *,
    preview_limit: int,
    confirm_ttl_seconds: int,
) -> RemoteDeletePresentation:
    cache_items = tuple(
        {"path": candidate.path, "sha": candidate.sha}
        for candidate in report.candidates
    )
    skip_messages: list[str] = []
    if report.unverified:
        skip_messages.append(
            f"安全跳过：{report.unverified} 张缺少已验证同步基准，请先执行 /立即同步 或 /推送到远程。"
        )
    if report.changed:
        skip_messages.append(
            f"安全跳过：{report.changed} 张远程内容已变化，不会删除。"
        )

    if not cache_items:
        message = [
            "没有发现可安全推送的本地删除。只有曾被本地索引记录、当前本地缺失且远程未变化的图片才会进入清单。"
        ]
        message.extend(skip_messages)
        return RemoteDeletePresentation(cache_items, "\n".join(message))

    examples = [
        item["path"].removeprefix("gallery/")
        for item in cache_items[:preview_limit]
    ]
    message = [
        f"发现 {len(cache_items)} 张本地已删除、远程仍存在的图片。",
        "预览：" + "、".join(examples),
    ]
    if len(cache_items) > preview_limit:
        message.append(f"另有 {len(cache_items) - preview_limit} 张未展示。")
    message.extend(skip_messages)
    message.extend(
        [
            "当前尚未删除任何云端文件。",
            f"确认无误后，请在 {confirm_ttl_seconds // 60} 分钟内发送：/确认推送本地删除 {len(cache_items)}",
            "如需放弃，请发送：/取消推送本地删除",
        ]
    )
    return RemoteDeletePresentation(cache_items, "\n".join(message))
