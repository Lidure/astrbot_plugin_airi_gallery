from __future__ import annotations

import asyncio
import base64 as b64mod
import hashlib
import json
import math
import re
import secrets
import threading
import time
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Image, Reply, At, Plain
from astrbot.api.star import Context, Star
from astrbot.core.utils.astrbot_path import get_astrbot_plugin_data_path
from astrbot.core.agent.tool import FunctionTool

try:
    from .gallery_contributions import QQContributionStore, qq_upload_sender
except ImportError:
    from gallery_contributions import QQContributionStore, qq_upload_sender

try:
    from .gallery_contribution_profiles import QQContributionProfileCache
except ImportError:
    from gallery_contribution_profiles import QQContributionProfileCache

try:
    from .gallery_contribution_poster import render_contribution_leaderboard as _render_contribution_leaderboard
except ImportError:
    from gallery_contribution_poster import render_contribution_leaderboard as _render_contribution_leaderboard

try:
    from .gallery_at_routing import direct_at_text, parse_natural_view, CommandHintCooldown, command_for
except ImportError:
    from gallery_at_routing import direct_at_text, parse_natural_view, CommandHintCooldown, command_for

try:
    from .gallery_llm import GalleryLLMService, event_session_key, request_allows_random
except ImportError:
    from gallery_llm import GalleryLLMService, event_session_key, request_allows_random

try:
    from astrbot.core.utils.quoted_message.onebot_client import OneBotClient
except Exception:
    OneBotClient = None

try:
    from .gallery_diagnostics import (
        GalleryDiagnostics,
        coerce_bounded_int,
        coerce_strict_bool,
        normalize_identifier_list,
    )
except ImportError:
    from gallery_diagnostics import (
        GalleryDiagnostics,
        coerce_bounded_int,
        coerce_strict_bool,
        normalize_identifier_list,
    )

try:
    from .gallery_config import (
        MODE_PREFIX,
        resolve_cloud_gallery_url,
        resolve_view_all_collage_compress,
        resolve_view_all_collage_scale,
        resolve_view_command_mode,
        resolve_view_forward_threshold,
    )
except ImportError:
    from gallery_config import (
        MODE_PREFIX,
        resolve_cloud_gallery_url,
        resolve_view_all_collage_compress,
        resolve_view_all_collage_scale,
        resolve_view_command_mode,
        resolve_view_forward_threshold,
    )


try:
    from .gallery_commands import (
        build_category_card_entry as _build_category_card_entry,
        match_view_all_command as _match_gallery_view_all_command,
        parse_delete_command as _parse_gallery_delete_command,
        match_view_command as _match_gallery_view_command,
        normalize_match_text as _normalize_gallery_match_text,
        parse_aliases as _parse_gallery_aliases,
        parse_view_target as _parse_gallery_view_target,
        replace_command_aliases as _replace_gallery_command_aliases,
        resolve_gallery_category_query as _resolve_gallery_category_query_impl,
        sanitize_component as _sanitize_gallery_component,
        should_handle_gallery_category_view as _should_handle_gallery_category_view,
        strip_at_prefix as _strip_gallery_at_prefix,
    )
except ImportError:
    from gallery_commands import (
        build_category_card_entry as _build_category_card_entry,
        match_view_all_command as _match_gallery_view_all_command,
        parse_delete_command as _parse_gallery_delete_command,
        match_view_command as _match_gallery_view_command,
        normalize_match_text as _normalize_gallery_match_text,
        parse_aliases as _parse_gallery_aliases,
        parse_view_target as _parse_gallery_view_target,
        replace_command_aliases as _replace_gallery_command_aliases,
        resolve_gallery_category_query as _resolve_gallery_category_query_impl,
        sanitize_component as _sanitize_gallery_component,
        should_handle_gallery_category_view as _should_handle_gallery_category_view,
        strip_at_prefix as _strip_gallery_at_prefix,
    )


try:
    from .gallery_reporting import (
        format_gallery_path_difference as _format_gallery_path_difference_impl,
        format_renumber_report as _format_renumber_report_impl,
        format_sync_report as _format_sync_report_impl,
        format_upload_match_label as _format_upload_match_label_impl,
        serialize_upload_decision as _serialize_upload_decision_impl,
    )
except ImportError:
    from gallery_reporting import (
        format_gallery_path_difference as _format_gallery_path_difference_impl,
        format_renumber_report as _format_renumber_report_impl,
        format_sync_report as _format_sync_report_impl,
        format_upload_match_label as _format_upload_match_label_impl,
        serialize_upload_decision as _serialize_upload_decision_impl,
    )

try:
    from .gallery_browse import sort_gallery_images
except ImportError:
    from gallery_browse import sort_gallery_images

try:
    from .gallery_upload_once import UploadOnceGuard
except ImportError:
    from gallery_upload_once import UploadOnceGuard

try:
    from .gallery_view_hints import ViewHintTracker
except ImportError:
    from gallery_view_hints import ViewHintTracker

try:
    from .gallery_random_views import RecentRandomViews
except ImportError:
    from gallery_random_views import RecentRandomViews


try:
    from .gallery_store import GalleryStore
except ImportError:
    from gallery_store import GalleryStore

try:
    from .gallery_thumbnail import make_gallery_thumbnail
except ImportError:
    from gallery_thumbnail import make_gallery_thumbnail

try:
    from .gallery_remote import GalleryRemote
except ImportError:
    from gallery_remote import GalleryRemote

try:
    from .gallery_sync import GallerySync
except ImportError:
    from gallery_sync import GallerySync

try:
    from .gallery_sync_conflicts import GallerySyncConflictManager
except ImportError:
    from gallery_sync_conflicts import GallerySyncConflictManager

try:
    from .gallery_migration import GalleryMigration, parse_migration_request
except ImportError:
    from gallery_migration import GalleryMigration, parse_migration_request

try:
    from .gallery_category_delete import GalleryCategoryDeletion
except ImportError:
    from gallery_category_delete import GalleryCategoryDeletion

try:
    from .gallery_chat_category_delete import GalleryChatCategoryDelete
except ImportError:
    from gallery_chat_category_delete import GalleryChatCategoryDelete

try:
    from .gallery_web_migration import GalleryWebMigration
except ImportError:
    from gallery_web_migration import GalleryWebMigration

try:
    from .generated_cache import cleanup_generated_files
except ImportError:
    from generated_cache import cleanup_generated_files

try:
    from .gallery_rendering import (
        build_upload_comparison_card as _build_upload_comparison_card,
        render_aliases_poster as _render_aliases_poster,
        render_category_list_poster as _render_category_list_poster,
        render_help_poster as _render_help_poster,
        draw_cute_background as _draw_cute_background,
        load_collage_font as _load_collage_font,
        resolve_gallery_font_path,
        paste_corner_overlay as _paste_corner_overlay_impl,
        text_size as _text_size,
        wrap_text as _wrap_text,
    )
except ImportError:
    from gallery_rendering import (
        build_upload_comparison_card as _build_upload_comparison_card,
        render_aliases_poster as _render_aliases_poster,
        render_category_list_poster as _render_category_list_poster,
        render_help_poster as _render_help_poster,
        draw_cute_background as _draw_cute_background,
        load_collage_font as _load_collage_font,
        resolve_gallery_font_path,
        paste_corner_overlay as _paste_corner_overlay_impl,
        text_size as _text_size,
        wrap_text as _wrap_text,
    )


def _paste_corner_overlay(
    canvas, overlay_path: Path, max_size: tuple[int, int], margin: int = 20
) -> None:
    _paste_corner_overlay_impl(
        canvas,
        overlay_path,
        max_size,
        margin,
        warning_logger=logger,
    )

try:
    from .gallery_safety import (
        GalleryPathDifference,
        ImageFingerprint,
        IndexedImage,
        IndexedUploadDecision,
        RenameStep,
        RemoteDeleteReport,
        UploadMatch,
        UploadPayloadTooLarge,
        compress_large_upload_image,
        decode_upload_image_batch,
        deduplicate_upload_candidates_by_content,
        extract_onebot_quoted_image_refs,
        git_blob_sha,
        is_remote_gallery_image_path,
        normalize_perceptual_manifest,
        present_remote_delete_report,
        read_bool_flag,
        resolve_gallery_category_dir,
        resolve_gallery_image_path,
        resolve_gallery_local_path,
        select_remote_delete_candidates,
        validate_image_payload,
    )
except ImportError:
    from gallery_safety import (
        GalleryPathDifference,
        ImageFingerprint,
        IndexedImage,
        IndexedUploadDecision,
        RenameStep,
        RemoteDeleteReport,
        UploadMatch,
        UploadPayloadTooLarge,
        compress_large_upload_image,
        decode_upload_image_batch,
        deduplicate_upload_candidates_by_content,
        extract_onebot_quoted_image_refs,
        git_blob_sha,
        is_remote_gallery_image_path,
        normalize_perceptual_manifest,
        present_remote_delete_report,
        read_bool_flag,
        resolve_gallery_category_dir,
        resolve_gallery_image_path,
        resolve_gallery_local_path,
        select_remote_delete_candidates,
        validate_image_payload,
    )


PLUGIN_NAME = "astrbot_plugin_airi_gallery"
DEFAULT_CATEGORY = "default"
VIEW_RANGE_MAX = 50
UPLOAD_BATCH_MAX = 100
UPLOAD_ACK_DELAY_SECONDS = 3.0
UPLOAD_BATCH_COMPARE_MAX = 20
REMOTE_DELETE_CONFIRM_TTL = 300
REMOTE_DELETE_PREVIEW_LIMIT = 20
SIMILAR_UPLOAD_CONFIRM_TTL = 300
PERCEPTUAL_MAX_DISTANCE = 6
GALLERY_INDEX_PATH = "gallery/gallery_index.json"
GALLERY_INDEX_ALGORITHM = "dhash64-nn-white-v1"
GITHUB_TREE_CREATE_MAX_ATTEMPTS = 3
GITHUB_TREE_CREATE_RETRY_STATUSES = {0, 500, 502, 503, 504}
GITHUB_TREE_CREATE_RETRY_BASE_DELAY_SECONDS = 1.0
GITHUB_TREE_CREATE_CHUNK_SIZE = 250
GITHUB_TREE_MUTATION_CHUNK_SIZE = 100
CURRENT_PLUGIN_VERSION = "v2.12.23"
UPDATE_METADATA_URL = "https://raw.githubusercontent.com/Lidure/astrbot_plugin_airi_gallery/main/metadata.yaml"
UPDATE_CACHE_SECONDS = 600.0
_GIT_REQUEST_STATE = threading.local()
IMAGE_SUFFIXES = {
    ".bmp",
    ".gif",
    ".jpeg",
    ".jpg",
    ".jfif",
    ".png",
    ".tif",
    ".tiff",
    ".webp",
}

# 命令快捷方式映射：快捷命令 → 完整命令（均含 / 前缀）
COMMAND_ALIASES = {
    "/sz": "/上传",
    "/看最近": "/看最近上传",
}

def _sanitize_component(value: str) -> str:
    return _sanitize_gallery_component(
        value, default_category=DEFAULT_CATEGORY
    )


def _authenticated_web_username() -> str:
    username = None
    try:
        from astrbot.api.web import request as plugin_request

        username = plugin_request.username
    except (ImportError, RuntimeError, AttributeError):
        pass
    if isinstance(username, str) and username.strip():
        return username.strip()

    try:
        from quart import g
        username = getattr(g, "username", None)
    except (ImportError, RuntimeError, AttributeError):
        return ""
    return username.strip() if isinstance(username, str) else ""


def _is_authenticated_web_request() -> bool:
    return bool(_authenticated_web_username())


def _is_image_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES


def _image_sort_key(path: Path, base: Path | None = None) -> tuple[int, int, str]:
    rel = path.relative_to(base).as_posix().lower() if base else path.as_posix().lower()
    if path.stem.isdigit():
        return (0, int(path.stem), rel)
    return (1, 0, rel)


class GalleryCatalogTool(FunctionTool):
    """Read-only live folder / alias discovery for the main AstrBot LLM."""

    def __init__(self, plugin: "Main"):
        super().__init__(
            name="gallery_catalog",
            description=(
                "查询机器人自己的 Airi Gallery 画廊：实际有哪些表情包分类、"
                "对应角色别名、图片数量。用户问画廊有什么或某个名称是否可用时调用。"
                "所有分类和别名均实时从画廊与 WebUI 昵称配置读取，分页返回，不能编造。"
                "需要发图片时再调用 gallery_send。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "可选：分类名、角色昵称或关键词；省略可分页浏览整个画廊。",
                    },
                    "page": {
                        "type": "integer",
                        "description": "从 1 开始的页码，默认 1，每页最多 20 个分类。",
                    },
                },
                "required": [],
            },
        )
        self._plugin = plugin

    async def call(self, context, **kwargs):
        keyword = str(kwargs.get("keyword") or "").strip()
        try:
            page = int(kwargs.get("page", 1))
        except (TypeError, ValueError):
            page = 1
        result = self._plugin.gallery_llm_service.catalog(keyword, page)
        if hasattr(self._plugin, "_queue_llm_command_hint") and "没有匹配的分类或别名" not in result:
            # Catalog lookups used internally by gallery_send should not override
            # a more useful send recommendation.
            event = context.context.event
            self._plugin._queue_llm_command_hint(event, "/查看画廊")
        return result


class GalleryTool(FunctionTool):
    """Send category images, never fall back to random for unknown targets."""

    def __init__(self, plugin: "Main"):
        super().__init__(
            name="gallery_send",
            description=(
                "从机器人自己的 Airi Gallery 画廊实际发送图片/表情包到当前 QQ 会话。"
                "仅在用户明确要求发送图片或对话确实适合发表情包时调用；不要只因提到角色就发图。"
                "category 填用户的角色名、别名或分类名（可用 gallery_catalog 查询）。"
                "未指定角色且明确要求随机图片时才允许留空；找不到指定分类绝不随机乱发。"
                "不要虚构分类、别名或图片内容。"
            ),
            parameters={
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": (
                            "用户要求的分类名或任意中文别名，如 桃井爱莉；"
                            "只有明确想随机发图时才留空或填写'随机'。"
                        ),
                    },
                    "count": {
                        "type": "integer",
                        "description": "发送数量，默认 1，受画廊配置上限限制。",
                    },
                },
                "required": [],
            },
        )
        self._plugin = plugin

    async def call(self, context, **kwargs):
        event = context.context.event
        plugin = self._plugin
        service = plugin.gallery_llm_service
        requested = str(kwargs.get("category") or "").strip()
        original_message = str(getattr(event, "message_str", "") or "").strip()
        query = requested or original_message

        if requested:
            category = service.resolve(requested)
            if not category and requested not in ("随机", "随便", "任意"):
                return (
                    f"画廊没有找到“{requested}”对应的分类或昵称，未发送任何图片。"
                    "请先调用 gallery_catalog 查询正确的名称，或询问用户。"
                )
        else:
            category = service.resolve(original_message)
            if not category and not request_allows_random(original_message):
                return (
                    "无法确定用户想看的画廊分类，未发送图片。"
                    "请先调用 gallery_catalog 查找角色/别名；"
                    "只有用户明确要求随机图时才可以不指定分类。"
                )

        try:
            count = int(kwargs.get("count", 1))
        except (TypeError, ValueError):
            count = 1
        count = max(1, min(plugin.view_multiple_max, count))
        images = service.images_for(category)
        if not images:
            return (
                f"图库分类“{category}”目前没有图片，未发送。" if category
                else "画廊中目前没有可发送的图片。"
            )
        session = event_session_key(event)
        picks = service.choose(images, count, session)
        sent_paths = []
        if len(picks) >= plugin.view_forward_threshold:
            sent_paths = await plugin._send_as_forward(event, picks)
        else:
            for path in picks:
                try:
                    await event.send(event.image_result(str(path)))
                except Exception as exc:
                    logger.warning(f"[Gallery LLM] 图片发送失败：{type(exc).__name__}")
                    break
                sent_paths.append(path)
        for path in sent_paths:
            service.remember(path, session)
        sent = len(sent_paths)
        if sent != len(picks):
            return f"画廊图片发送中断，已成功发送 {sent}/{len(picks)} 张。"
        if sent and hasattr(plugin, "_queue_llm_command_hint"):
            command = plugin._llm_shortcut_for(category, sent)
            # A successful send is more specific than a preceding catalog query.
            if event.get_extra("airi_gallery_command_hint") == "/查看画廊":
                event.set_extra("airi_gallery_command_hint", None)
            plugin._queue_llm_command_hint(event, command)
        if category:
            return f"已从 {category} 分类发送 {sent} 张图片。"
        return f"已从画廊随机发送 {sent} 张图片。"


class Main(Star):
    def __init__(self, context: Context, config=None) -> None:
        super().__init__(context)
        self.config = config or {}
        self.plugin_data_dir = Path(get_astrbot_plugin_data_path()) / PLUGIN_NAME
        self.gallery_root = self.plugin_data_dir / "gallery"
        self.gallery_root.mkdir(parents=True, exist_ok=True)
        self.store = GalleryStore(
            self.plugin_data_dir,
            self.gallery_root,
            image_suffixes=IMAGE_SUFFIXES,
            sanitize_component=_sanitize_component,
            default_category=DEFAULT_CATEGORY,
            logger=logger,
            perceptual_max_distance=PERCEPTUAL_MAX_DISTANCE,
        )
        self.store.load_hash_index()
        # 从零开始记录 QQ 聊天上传贡献；与图库和远程索引分离保存。
        self.qq_contributions = QQContributionStore(
            self.plugin_data_dir / "qq_upload_contributions.json"
        )
        self._contribution_profiles = QQContributionProfileCache()
        self.view_command_mode = self._resolve_view_command_mode()
        self.collage_font_path = resolve_gallery_font_path(self.plugin_data_dir, str(self.config.get("collage_font_path", "") or "").strip() or None)
        self.view_forward_threshold = resolve_view_forward_threshold(self.config)
        self.view_multiple_max = coerce_bounded_int(
            self.config.get("view_multiple_max", 10),
            default=10,
            minimum=1,
            maximum=50,
        )
        self.view_hint_enabled = coerce_strict_bool(
            self.config.get("view_hint_enabled", True)
        )
        self._view_hint_tracker = ViewHintTracker()
        self.view_repeat_avoidance_enabled = coerce_strict_bool(
            self.config.get("view_repeat_avoidance_enabled", True)
        )
        self._recent_random_views = RecentRandomViews()
        self.view_all_collage_compress = self._resolve_view_all_collage_compress()
        self.view_all_collage_scale = self._resolve_view_all_collage_scale()
        # 权限相关配置
        self.use_permission = coerce_strict_bool(
            self.config.get("use_permission", False)
        )
        self.admins = {
            entry
            for entry in (normalize_identifier_list(self.config.get("admins", [])) or [])
            if entry
        }
        self.whitelist = {
            entry
            for entry in (
                normalize_identifier_list(self.config.get("whitelist", [])) or []
            )
            if entry
        }
        self.llm_tool_enabled = coerce_strict_bool(
            self.config.get("llm_tool_enabled", False)
        )
        self._llm_command_hint_tracker = CommandHintCooldown()
        self.category_aliases = self._parse_aliases(self.config.get("category_aliases") or [])

        self.gallery_llm_service = GalleryLLMService(
            list_categories=self._list_category_names,
            get_aliases=lambda: self.category_aliases,
            category_images=self._iter_category_images,
            all_images=self._iter_image_files,
        )

        # Git 远程同步事务状态由 GallerySync 单独拥有；Main 仅保留兼容代理。
        self._gallery_write_lock = self.store.write_lock
        self.remote = GalleryRemote(
            self.config,
            logger=logger,
            request_state=_GIT_REQUEST_STATE,
        )
        self.sync = GallerySync(
            self.store,
            self.remote,
            self.config,
            image_suffixes=IMAGE_SUFFIXES,
            logger=logger,
            gallery_write_lock=self._gallery_write_lock,
            manifest_path=GALLERY_INDEX_PATH,
            manifest_algorithm=GALLERY_INDEX_ALGORITHM,
            remote_manifest_reader=self._read_remote_perceptual_manifest,
            manifest_payload_factory=self._gallery_manifest_payload,
            manifest_publisher=self._publish_gallery_manifest,
        )
        self.sync_conflict_manager = GallerySyncConflictManager(
            self.store,
            self.sync,
            self.remote,
            image_suffixes=IMAGE_SUFFIXES,
            backup_dir=self.plugin_data_dir / "sync_conflict_backups",
            logger=logger,
        )
        self.migration = GalleryMigration(self.store, self.sync, self.remote)
        self.web_migration = GalleryWebMigration(self.migration, self.sync)
        self.category_deletion = GalleryCategoryDeletion(self.store, self.sync, self.remote)
        self.chat_category_delete = GalleryChatCategoryDelete(self.category_deletion)
        self._migration_previews: dict[str, dict] = {}
        self._migration_preview_lock = threading.RLock()
        self.diagnostics = GalleryDiagnostics(
            self.config,
            gallery_root=self.gallery_root,
            hash_index_path=self.store.hash_index_path,
            image_suffixes=frozenset(IMAGE_SUFFIXES),
            remote=self.remote,
            current_version=CURRENT_PLUGIN_VERSION,
            update_metadata_url=UPDATE_METADATA_URL,
            update_cache_seconds=UPDATE_CACHE_SECONDS,
            logger=logger,
        )
        self._remote_delete_previews: dict[str, dict] = {}
        self._remote_delete_preview_lock = threading.RLock()
        self._pending_similar_uploads: dict[str, dict] = {}
        self._pending_similar_upload_lock = threading.RLock()
        self._upload_once = UploadOnceGuard()
        self._pending_api_similar_uploads: dict[str, dict] = {}
        self._pending_api_similar_upload_lock = threading.RLock()

        if self.llm_tool_enabled:
            self.context.add_llm_tools(GalleryCatalogTool(self))
            self.context.add_llm_tools(GalleryTool(self))

        context.register_web_api(
            f"/{PLUGIN_NAME}/aliases",
            self._api_get_aliases,
            ["GET"],
            "Get category aliases",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/aliases/save",
            self._api_save_aliases,
            ["POST"],
            "Save category aliases",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/categories",
            self._api_get_categories,
            ["GET"],
            "Get category list",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/category_images",
            self._api_category_images,
            ["GET"],
            "Get images in category",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/delete_category",
            self._api_delete_category,
            ["POST"],
            "Preview and confirm safe category deletion",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/upload",
            self._api_upload_images,
            ["POST"],
            "Upload images to category",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/fast_upload",
            self._api_fast_upload_images,
            ["POST"],
            "Fast upload images without content duplicate checks",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/category_image",
            self._api_category_image,
            ["GET"],
            "Serve single image",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/category_thumbnail",
            self._api_category_thumbnail,
            ["GET"],
            "Serve small image thumbnails for the authenticated move preview",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/delete_image",
            self._api_delete_image,
            ["POST"],
            "Delete image from category",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/move_images",
            self._api_move_images,
            ["POST"],
            "Preview, confirm, or cancel a safe category move",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/sync_conflicts",
            self._api_sync_conflicts,
            ["GET"],
            "List authenticated GitHub gallery content conflicts",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/sync_conflict_preview",
            self._api_sync_conflict_preview,
            ["GET"],
            "Preview both sides of a snapshot-bound gallery conflict",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/sync_conflict_history",
            self._api_sync_conflict_history,
            ["GET"],
            "List authenticated gallery sync conflict handling history",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/sync_conflicts",
            self._api_resolve_sync_conflict,
            ["POST"],
            "Resolve one confirmed GitHub gallery content conflict",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/pub/categories",
            self._api_pub_categories,
            ["GET"],
            "Public categories list",
        )
        context.register_web_api(
            f"/{PLUGIN_NAME}/pub/upload",
            self._api_pub_upload,
            ["POST"],
            "Public upload with token",
        )

    async def initialize(self):
        """初始化图库；Git 模式先同步，不在单端擅自改写编号。"""
        if not hasattr(self, "_shutdown_event"):
            self._shutdown_event = threading.Event()
        if not hasattr(self, "_startup_sync_thread"):
            self._startup_sync_thread = None
        self._shutdown_event.clear()
        self._git_push_cancelled = False
        if coerce_strict_bool(self.config.get("git_sync_enabled", False)):
            self._validate_git_config()
            if self._git_sync_enabled:
                self.sync.start_background_sync()
        else:
            await self._normalize_gallery_tree()
        self.diagnostics.start_background()

    async def terminate(self):
        """插件卸载时停止后台同步并等待已启动的同步线程退出。"""
        await self.sync.stop_background_sync()

        await self.diagnostics.stop_background()

    def _event_gallery_command_text(self, event: AstrMessageEvent) -> str:
        """Preserve explicit / and numeric # prefixes removed by WakingCheck.

        Use the original message when it starts with an explicit gallery
        prefix, including fullwidth #. Never synthesize a prefix for chat.
        """
        processed = self._strip_at_prefix((event.message_str or "").strip())
        raw = getattr(getattr(event, "message_obj", None), "message_str", None)
        if isinstance(raw, str):
            original = self._strip_at_prefix(raw.strip())
            if original.startswith(("/", "#", "＃")):
                return original
        return processed

    @filter.event_message_type(filter.EventMessageType.ALL, priority=2)
    async def handle_at_gallery_request(self, event: AstrMessageEvent):
        if not coerce_strict_bool(self.config.get("at_natural_view_enabled", True)):
            return
        text = direct_at_text(event, At, Plain)
        if not text:
            return
        # Existing explicit slash and hash commands retain their own routing.
        if text.startswith(("/", "／", "#", "＃")):
            return
        # Respect registered commands belonging to other plugins.
        for handler in event.get_extra("activated_handlers") or []:
            if any(type(f).__name__ in {"CommandFilter", "CommandGroupFilter"}
                   for f in getattr(handler, "event_filters", ())):
                if "astrbot_plugin_airi_gallery" not in str(getattr(handler, "handler_module_path", "")):
                    return
        default = coerce_bounded_int(self.config.get("at_natural_view_count", 3),
                                     default=min(3, self.view_multiple_max), minimum=1, maximum=self.view_multiple_max)
        action = parse_natural_view(text, self._list_category_names(), self.category_aliases, default)
        if not action:
            return
        kind, payload = action
        # Only the read-only actions listed here can be reached.
        event.should_call_llm(True)
        try:
            if kind == "list_categories":
                await self._handle_list_categories(event)
            elif kind == "help":
                await self._send_help_response(event, detailed=False)
            elif kind == "view_category":
                await self._handle_view_category(event, payload)
            elif kind == "view_multiple":
                await self._handle_view_multiple(event, *payload)
            elif kind == "random_draw":
                await self._handle_random_draw(event, payload)
        finally:
            event.stop_event()

    def _llm_shortcut_for(self, category, count):
        command = command_for(category, count, self._view_command_prefix())
        expected = ("random_draw", count) if not category else (
            ("view_category", category) if count == 1 else ("view_multiple", (category, count))
        )
        if self._parse_action(command) == expected:
            return command
        # Some category names collide with reserved commands or numeric IDs.
        # Recommend the catalog instead of an incorrect shortcut.
        for alias, target in self.category_aliases.items():
            if target == category:
                command = command_for(alias, count, self._view_command_prefix())
                if self._parse_action(command) == expected:
                    return command
        return "/查看画廊"

    def _queue_llm_command_hint(self, event, command):
        if not coerce_strict_bool(self.config.get("llm_command_hint_enabled", True)):
            return
        if command and not event.get_extra("airi_gallery_hint_done") and not event.get_extra("airi_gallery_command_hint"):
            event.set_extra("airi_gallery_command_hint", command)

    @filter.on_decorating_result()
    async def decorate_gallery_command_hint(self, event: AstrMessageEvent):
        command = event.get_extra("airi_gallery_command_hint")
        result = event.get_result()
        if not command or not result or not result.chain or not result.is_llm_result():
            return
        # Streaming results cannot safely append text after it has been delivered.
        if "STREAMING" in result.result_content_type.name:
            return
        event.set_extra("airi_gallery_command_hint", None)
        event.set_extra("airi_gallery_hint_done", True)
        seconds = coerce_bounded_int(self.config.get("llm_command_hint_minutes", 30),
                                     default=30, minimum=0, maximum=1440) * 60
        chance = coerce_bounded_int(self.config.get("llm_command_hint_probability", 100),
                                    default=100, minimum=0, maximum=100)
        if not self._llm_command_hint_tracker.claim(self._view_hint_scope(event), seconds, chance):
            return
        template = str(self.config.get("llm_command_hint_text") or "💡 下次直接发送「{command}」更方便哦～")
        if "{command}" not in template:
            template += " {command}"
        result.chain.append(Plain("\n" + template.replace("{command}", command)))

    @filter.event_message_type(filter.EventMessageType.ALL, priority=1)
    async def handle_gallery_message(self, event: AstrMessageEvent):
        text = self._event_gallery_command_text(event)
        if not text:
            return

        action = self._parse_action(text)
        if not action:
            return

        kind, payload = action
        try:
            if kind in {"help", "help_detail"}:
                await self._send_help_response(event, detailed=kind == "help_detail")
            elif kind == "import":
                if not self._is_allowed(event):
                    await event.send(event.plain_result("没有权限执行此操作。"))
                else:
                    report = await self._renumber_gallery_consistently()
                    await event.send(event.plain_result(self._format_renumber_report(report)))
            elif kind == "repair_duplicate_numbers":
                await self.cmd_repair_duplicate_numbers(event)
            elif kind == "push_to_remote":
                if not self._is_allowed(event):
                    await event.send(event.plain_result("没有权限执行此操作。"))
                elif not self._git_sync_enabled:
                    await event.send(event.plain_result("Git 同步未启用，请先在配置中开启并填写仓库信息。"))
                else:
                    await event.send(event.plain_result("正在快速检查并推送本地新增/变更图片，可随时发送 /取消推送 终止。"))
                    ok, fail, skip = await asyncio.to_thread(self._git_push_all_local)
                    if self._git_push_cancelled:
                        await event.send(
                            event.plain_result(f"推送已取消：成功 {ok} 张，失败 {fail} 张，跳过 {skip} 张。")
                        )
                    else:
                        await event.send(
                            event.plain_result(f"推送完成：成功 {ok} 张，失败 {fail} 张，跳过已存在 {skip} 张。")
                        )
            elif kind == "sync_from_remote":
                if not self._is_allowed(event):
                    await event.send(event.plain_result("没有权限执行此操作。"))
                elif not self._git_sync_enabled:
                    await event.send(event.plain_result("Git 同步未启用，请先在配置中开启并填写仓库信息。"))
                else:
                    await event.send(event.plain_result("正在从远程仓库立即同步图片到本地。"))
                    result = await asyncio.to_thread(self._git_sync_from_remote)
                    if result.get("busy"):
                        await event.send(event.plain_result("已有同步任务正在进行，本次已跳过。"))
                    else:
                        await event.send(event.plain_result(self._format_sync_report(result)))
            elif kind == "cancel_push":
                if not self._is_allowed(event):
                    await event.send(event.plain_result("没有权限执行此操作。"))
                else:
                    self._git_push_cancelled = True
                    await event.send(
                        event.plain_result("已发送取消信号，推送将在当前文件完成后停止。")
                    )
            elif kind == "preview_migration":
                await self._handle_preview_migration(event, str(payload))
            elif kind == "confirm_migration":
                await self._handle_confirm_migration(event, payload)
            elif kind == "cancel_migration":
                await self._handle_cancel_migration(event)
            elif kind == "preview_local_deletes":
                await self._handle_preview_local_deletes(event)
            elif kind == "confirm_local_deletes":
                await self._handle_confirm_local_deletes(event, payload)
            elif kind == "cancel_local_deletes":
                await self._handle_cancel_local_deletes(event)
            elif kind == "view_number":
                await self._handle_view_number(event, int(payload))
            elif kind == "view_range":
                start, end = payload
                await self._handle_view_range(event, int(start), int(end))
            elif kind == "view_all_category":
                await self._handle_view_all_category(event, str(payload))
            elif kind == "view_category":
                await self._handle_view_category(event, str(payload))
            elif kind == "view_multiple":
                cat, cnt = payload
                await self._handle_view_multiple(event, str(cat), int(cnt))
            elif kind == "random_category_images":
                await self._handle_random_category_images(event, int(payload))
            elif kind == "random_category_images_invalid":
                prefix = self._view_command_prefix()
                await event.send(event.plain_result(f"格式：{prefix}看随机图片 或 {prefix}看随机图片 5，最多 {self.view_multiple_max} 张。"))
            elif kind == "random_draw":
                await self._handle_random_draw(event, int(payload))
            elif kind == "random_draw_invalid":
                await event.send(event.plain_result(f"格式：/抽表情 或 /抽表情 5，最多 {self.view_multiple_max} 张。"))
            elif kind == "list_categories":
                await self._handle_list_categories(event)
            elif kind == "create_category":
                if not self._is_allowed(event):
                    await event.send(event.plain_result("没有权限执行此操作。"))
                else:
                    await self._handle_create_category(event, str(payload))
            elif kind == "upload":
                await self._handle_upload(event, str(payload))
            elif kind == "force_similar_upload":
                await self._handle_force_similar_upload(event)
            elif kind == "dedupe_gallery":
                if not self._is_allowed(event):
                    await event.send(event.plain_result("没有权限执行此操作。"))
                else:
                    removed, details = await self._dedupe_gallery(str(payload) if payload else None)
                    if payload:
                        await event.send(event.plain_result(f"已清理《{payload}》重复图片 {removed} 张。"))
                    else:
                        await event.send(event.plain_result(f"已清理全局重复图片 {removed} 张。"))
                    if details:
                        await event.send(event.plain_result("示例删除：" + "，".join(details[:5])))
            elif kind == "delete_invalid":
                await event.send(event.plain_result("格式：/删除123 或 /删除 123 456（仅支持数字编号）"))
            elif kind == "delete":
                if not self._is_allowed(event):
                    await event.send(event.plain_result("没有权限执行此操作。"))
                else:
                    await self._handle_delete(event, payload)
            elif kind == "view_recent":
                await self._handle_view_recent(event, int(payload))
            else:
                return
            event.stop_event()
        except Exception as e:
            logger.error(f"Gallery handler error: {e}")
            event.stop_event()

    @filter.command("airi_gallery")
    async def airi_gallery(self, event: AstrMessageEvent):
        """显示画廊简洁帮助。"""
        await self._send_help_response(event)

    @filter.command("画廊检查")
    async def cmd_gallery_diagnostics(self, event: AstrMessageEvent):
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        try:
            report = await asyncio.to_thread(self.diagnostics.run)
            await event.send(event.plain_result(report.render_chat()))
        except Exception as exc:
            logger.error(
                f"[画廊检查] 命令执行失败：{type(exc).__name__}"
            )
            await event.send(event.plain_result("画廊检查暂时无法完成，请稍后重试。"))

    @filter.command("看", alias={"看看", "查看"})
    async def cmd_look(self, event: AstrMessageEvent):
        """兼容性的展示命令占位，用于在 AstrBot 命令列表中显示 `/看看` 前缀形式。"""
        # 使用原始消息解析，避免将普通聊天自动补成 '/看看' 命令。
        text = self._event_gallery_command_text(event)
        action = self._parse_action(text)
        if action and action[0] == "view_category":
            await self._handle_view_category(event, str(action[1]))

    @filter.command("看随机图片", alias={"查看随机图片"})
    async def cmd_random_category_images(self, event: AstrMessageEvent):
        """只从分类名含「图片」的分类中随机看图，沿用看图前缀模式。"""
        text = self._event_gallery_command_text(event)
        action = self._parse_action(text)
        if action and action[0] == "random_category_images":
            await self._handle_random_category_images(event, int(action[1]))
        elif action and action[0] == "random_category_images_invalid":
            prefix = self._view_command_prefix()
            await event.send(event.plain_result(
                f"格式：{prefix}看随机图片 或 {prefix}看随机图片 5，最多 {self.view_multiple_max} 张。"
            ))

    @filter.command("分类列表")
    async def cmd_list_categories(self, event: AstrMessageEvent):
        """用于在 AstrBot 命令列表中显示 `/分类列表`。"""
        await self._handle_list_categories(event)

    @filter.command("创建")
    async def cmd_create(self, event: AstrMessageEvent):
        """注册 `/创建` 命令显示在命令列表并创建分类（参数跟随命令）。"""
        text = self._normalize_command_text(event, "创建")
        action = self._parse_action(text)
        if action and action[0] == "create_category":
            if not self._is_allowed(event):
                await event.send(event.plain_result("没有权限执行此操作。"))
            else:
                await self._handle_create_category(event, str(action[1]))

    @filter.command("查看贡献")
    async def cmd_view_my_contribution(self, event: AstrMessageEvent):
        """QQ 群聊/私聊查询自己累计成功上传的图片数量。"""
        # AstrBot 的 WakingStage 会从 event.message_str 剥离唤醒前缀（如 /），
        # 但 event.message_obj.message_str 仍保留原始纯文本。
        normalized = self._strip_at_prefix((event.message_str or "").strip())
        if normalized not in {"/查看贡献", "查看贡献"}:
            return

        original = getattr(getattr(event, "message_obj", None), "message_str", None)
        if isinstance(original, str):
            # 原文必须是带 / 的完整命令，避免 QQ 私聊的自然语言误触发。
            if self._strip_at_prefix(original.strip()) != "/查看贡献":
                return
        elif normalized != "/查看贡献":
            # 测试/特殊适配器缺少原文时仅接受能确认带前缀的消息。
            return
        await self._handle_view_my_contribution(event)

    async def _handle_view_my_contribution(self, event: AstrMessageEvent):
        identity = qq_upload_sender(event)
        if identity is None:
            await event.send(event.plain_result(
                "仅支持在 QQ 中查询自己的画廊贡献，请发送 /查看贡献。"
            ))
            return

        sender_id, _ = identity
        try:
            total = self.qq_contributions.get(sender_id)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.error("[Gallery] QQ 贡献查询失败：%s", type(exc).__name__)
            await event.send(event.plain_result(
                "贡献统计暂时无法读取，请稍后再试或联系管理员检查统计文件。"
            ))
            return

        if total == 0:
            message = "你目前累计为画廊贡献了 0 张图片。欢迎回复图片并使用 /上传<分类> 投稿！"
        else:
            message = f"你目前累计为画廊贡献了 {total} 张图片，感谢你的分享！"
        message += "\n发送 /贡献榜 查看全图库贡献排行。"
        await event.send(event.plain_result(message))

    @filter.command("贡献榜", alias={"查看贡献榜", "贡献排行", "查看贡献排行"})
    async def cmd_contribution_leaderboard(self, event: AstrMessageEvent):
        """QQ 群聊/私聊查看全图库累计贡献榜；只接受显式完整命令。"""
        commands = {"贡献榜", "查看贡献榜", "贡献排行", "查看贡献排行"}
        slash_commands = {"/" + command for command in commands}
        normalized = self._strip_at_prefix((event.message_str or "").strip())
        if normalized not in commands | slash_commands:
            return
        original = getattr(getattr(event, "message_obj", None), "message_str", None)
        if isinstance(original, str):
            raw = self._strip_at_prefix(original.strip())
            if raw not in slash_commands or normalized not in {raw, raw[1:]}:
                return
        elif normalized not in slash_commands:
            return
        event.stop_event()
        await self._handle_contribution_leaderboard(event)

    async def _handle_contribution_leaderboard(self, event: AstrMessageEvent):
        identity = qq_upload_sender(event)
        if identity is None:
            await event.send(event.plain_result("仅支持在 QQ 中查询画廊贡献榜。"))
            return
        sender_id, _ = identity
        try:
            board = await asyncio.to_thread(self.qq_contributions.leaderboard, sender_id)
            message = board.render(sender_id)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.error("[Gallery] QQ 贡献榜读取失败：%s", type(exc).__name__)
            await event.send(event.plain_result(
                "贡献统计暂时无法读取，请稍后再试或联系管理员检查统计文件。"
            ))
            return
        try:
            profiles = await self._contribution_profiles.resolve(
                event, [account for _, account, _ in board.entries]
            )
            image_path = await asyncio.to_thread(
                self._build_contribution_leaderboard_image, board, sender_id, profiles
            )
            if image_path:
                await event.send(event.image_result(str(image_path)))
                return
        except Exception as exc:
            logger.warning("[Gallery] 贡献榜图片生成或发送失败，使用文字榜单：%s", type(exc).__name__)
        await event.send(event.plain_result(message))

    def _build_contribution_leaderboard_image(self, board, sender_id: str, profiles) -> Path:
        output_dir = self._prepare_generated_output_dir()
        # Unique path per request; never let concurrent queries show another user's own rank.
        output_path = output_dir / f"contribution_rank_{time.time_ns()}_{secrets.token_hex(6)}.png"
        return _render_contribution_leaderboard(
            board, sender_id, output_path,
            profiles=profiles, font_path=self.collage_font_path,
            decoration_path=Path(__file__).resolve().parent / "assets" / "contribution_mascot.webp",
        )

    @filter.command("强制上传")
    async def cmd_force_upload(self, event: AstrMessageEvent):
        """仅绕过最近一次感知相似提示；完全重复仍然禁止上传。"""
        await self._handle_force_similar_upload(event)

    @filter.regex(r"^/上传\S+")
    async def cmd_upload_without_space(self, event: AstrMessageEvent):
        """兼容 `/上传分类` 这种命令与分类之间没有空格的写法。"""
        text = (event.message_str or "").strip()
        text = self._strip_at_prefix(text) if text else ""
        action = self._parse_action(text)
        if action and action[0] == "upload":
            await self._handle_upload(event, str(action[1]))
            event.stop_event()

    @filter.command("上传")
    async def cmd_upload(self, event: AstrMessageEvent):
        """注册 `/上传` 命令显示在命令列表并处理上传逻辑。"""
        text = self._normalize_command_text(event, "上传")
        action = self._parse_action(text)
        if action and action[0] == "upload":
            await self._handle_upload(event, str(action[1]))

    @filter.command("sz")
    async def cmd_sz(self, event: AstrMessageEvent):
        """`/上传` 的快捷命令 `/sz`。"""
        text = self._normalize_command_text(event, "sz")
        action = self._parse_action(text)
        if action and action[0] == "upload":
            await self._handle_upload(event, str(action[1]))

    @filter.command("删除")
    async def cmd_delete(self, event: AstrMessageEvent):
        """Handle only an explicit slash delete command, never LLM chat."""
        # WakingCheck removes '/' from event.message_str but preserves the raw
        # message in message_obj.message_str. Never invent a slash here.
        text = self._event_gallery_command_text(event)
        if not text.startswith("/"):
            return
        action = self._parse_action(text)
        if not action or action[0] not in {"delete", "delete_invalid"}:
            return
        try:
            if action[0] == "delete_invalid":
                await event.send(event.plain_result(
                    "格式：/删除123 或 /删除 123 456（仅支持数字编号）"
                ))
            elif not self._is_allowed(event):
                await event.send(event.plain_result("没有权限执行此操作。"))
            else:
                await self._handle_delete(event, action[1])
        finally:
            # A recognized command must not fall through to the LLM, even if
            # the parameters were rejected or a handler failed.
            event.stop_event()

    @staticmethod
    def _chat_category_delete_arg(event: AstrMessageEvent, command: str) -> str | None:
        """Parse only a literal / command from the original, pre-wake message.

        WakingCheck consumes '/' in event.message_str, so don't infer slash
        from processed text: that could turn ordinary chat into a deletion.
        """
        original = getattr(getattr(event, "message_obj", None), "message_str", None)
        if not isinstance(original, str):
            return None
        original = _strip_gallery_at_prefix(original.strip())
        match = re.fullmatch(
            rf"/{re.escape(command)}(?:[ \t]+([^\r\n]*))?", original
        )
        return match.group(1).strip() if match and match.group(1) else (
            "" if match else None
        )

    @staticmethod
    def _chat_category_delete_actor(event: AstrMessageEvent) -> str | None:
        """Bind a pending deletion to the real AstrBot admin, bot and chat."""
        try:
            if not event.is_admin():
                return None
            platform = str(event.get_platform_name() or "").strip()
            bot = str(event.get_self_id() or "").strip()
            group = str(event.get_group_id() or "private").strip()
            sender = str(event.get_sender_id() or "").strip()
            if not platform or not bot or not sender:
                return None
            return f"chat:{platform}|{bot}|{group}|{sender}"
        except (AttributeError, TypeError, ValueError):
            return None

    @filter.command("删除分类")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def cmd_delete_category(self, event: AstrMessageEvent):
        """Admin-only: delete empty categories, or preview non-empty ones."""
        category = self._chat_category_delete_arg(event, "删除分类")
        if category is None:
            return
        actor = self._chat_category_delete_actor(event)
        if actor is None:
            await event.send(event.plain_result("仅 AstrBot 管理员可以删除画廊分类。"))
            return
        if not category:
            await event.send(event.plain_result("格式：/删除分类 分类名（请填写真实分类名，不是昵称）"))
            return
        result = await asyncio.to_thread(self.chat_category_delete.start, actor, category)
        if not result.get("ok"):
            await event.send(event.plain_result(
                "删除分类预览失败：" + str(result.get("error", "未知错误"))
            ))
        elif result.get("pending"):
            await event.send(event.plain_result(
                f"⚠️ 分类「{result['category']}」共有 {result['count']} 张图片。"
                "确定后将删除该分类及全部图片"
                + ("，并同步更新 GitHub 索引。" if result.get("remote") else "。")
                + f"\n请在 5 分钟内发送：/确认删除分类 {result['category']}"
                + "\n如需放弃，发送：/取消删除分类"
            ))
        else:
            await event.send(event.plain_result(
                f"已删除空分类「{result['category']}」，其余图片未受影响。"
            ))

    @filter.command("确认删除分类")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def cmd_confirm_delete_category(self, event: AstrMessageEvent):
        """Admin-only: execute a confirmed, same-session category deletion."""
        category = self._chat_category_delete_arg(event, "确认删除分类")
        if category is None:
            return
        actor = self._chat_category_delete_actor(event)
        if actor is None:
            await event.send(event.plain_result("仅 AstrBot 管理员可以确认删除。"))
            return
        if not category:
            await event.send(event.plain_result("格式：/确认删除分类 完整分类名"))
            return
        result = await asyncio.to_thread(self.chat_category_delete.confirm, actor, category)
        if result.get("ok"):
            await event.send(event.plain_result(
                f"已删除分类「{result['category']}」及其 {result['deleted']} 张图片。"
                + (" GitHub 索引已同步更新。" if result.get("remote") else "")
            ))
        else:
            await event.send(event.plain_result(
                "删除分类未执行：" + str(result.get("error", "未知错误"))
            ))

    @filter.command("取消删除分类")
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def cmd_cancel_delete_category(self, event: AstrMessageEvent):
        """Admin-only: revoke this chat actor's pending deletion."""
        tail = self._chat_category_delete_arg(event, "取消删除分类")
        if tail is None:
            return
        actor = self._chat_category_delete_actor(event)
        if actor is None:
            await event.send(event.plain_result("仅 AstrBot 管理员可以取消删除。"))
            return
        if tail:
            await event.send(event.plain_result("格式：/取消删除分类（无需追加分类名）"))
            return
        result = await asyncio.to_thread(self.chat_category_delete.cancel, actor)
        if result.get("ok"):
            await event.send(event.plain_result(
                f"已取消删除分类「{result['category']}」，所有图片均已保留。"
            ))
        else:
            await event.send(event.plain_result(
                str(result.get("error", "没有待取消的分类删除"))
            ))

    @filter.command("看最近上传")
    async def cmd_view_recent(self, event: AstrMessageEvent):
        """注册 `/看最近上传` 命令，按实际图片数量和配置阈值决定发送方式。"""
        text = self._normalize_command_text(event, "看最近上传")
        action = self._parse_action(text)
        if action and action[0] == "view_recent":
            await self._handle_view_recent(event, int(action[1]))

    @filter.command("看最近")
    async def cmd_view_recent_short(self, event: AstrMessageEvent):
        """`/看最近上传` 的快捷命令 `/看最近`。"""
        text = self._normalize_command_text(event, "看最近")
        action = self._parse_action(text)
        if action and action[0] == "view_recent":
            await self._handle_view_recent(event, int(action[1]))

    @filter.command("抽表情")
    async def cmd_random_draw(self, event: AstrMessageEvent):
        """从全图库随机抽取 1 张或 N 张图片或表情包。"""
        text = self._normalize_command_text(event, "抽表情")
        action = self._parse_action(text)
        if not action:
            return
        if action[0] == "random_draw":
            await self._handle_random_draw(event, int(action[1]))
        elif action[0] == "random_draw_invalid":
            await event.send(event.plain_result(f"格式：/抽表情 或 /抽表情 5，最多 {self.view_multiple_max} 张。"))

    @filter.command("导入图库")
    async def cmd_import(self, event: AstrMessageEvent):
        """注册 `/导入图库` 命令显示在命令列表并触发导入整理。"""
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        report = await self._renumber_gallery_consistently()
        await event.send(event.plain_result(self._format_renumber_report(report)))

    @filter.command("修复编号冲突")
    async def cmd_repair_duplicate_numbers(self, event: AstrMessageEvent):
        """仅修复重复数字编号，保留其余图片编号。"""
        if self._event_gallery_command_text(event) != "/修复编号冲突":
            return
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            event.stop_event()
            return
        await event.send(event.plain_result("正在检查重复编号，仅修复冲突图片，请稍候。"))
        report = await self._repair_duplicate_numbers()
        await event.send(event.plain_result(self._format_duplicate_repair_report(report)))
        event.stop_event()

    @filter.command("去重图库")
    async def cmd_dedupe_gallery(self, event: AstrMessageEvent):
        """注册 `/去重图库` 命令，用于清理本地图库重复图片。"""
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        text = self._normalize_command_text(event, "去重图库")
        action = self._parse_action(text)
        category = None
        if action and action[0] == "dedupe_gallery":
            category = action[1] if action[1] else None
        removed, details = await self._dedupe_gallery(category)
        if category:
            await event.send(event.plain_result(f"已清理《{category}》重复图片 {removed} 张。"))
        else:
            await event.send(event.plain_result(f"已清理全局重复图片 {removed} 张。"))
        if details:
            await event.send(event.plain_result("示例删除：" + "，".join(details[:5])))

    @filter.command("推送到远程")
    async def cmd_push_to_remote(self, event: AstrMessageEvent):
        """将本地所有图片批量推送到 Git 远程仓库。"""
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        if not self._git_sync_enabled:
            await event.send(event.plain_result("Git 同步未启用，请先在配置中开启并填写仓库信息。"))
            return
        await event.send(event.plain_result("正在快速检查并推送本地新增/变更图片，可随时发送 /取消推送 终止。"))
        ok, fail, skip = await asyncio.to_thread(self._git_push_all_local)
        if self._git_push_cancelled:
            await event.send(
                event.plain_result(f"推送已取消：成功 {ok} 张，失败 {fail} 张，跳过 {skip} 张。")
            )
        else:
            await event.send(
                event.plain_result(f"推送完成：成功 {ok} 张，失败 {fail} 张，跳过已存在 {skip} 张。")
            )

    @filter.command("立即同步")
    async def cmd_sync_from_remote(self, event: AstrMessageEvent):
        """立即从 Git 远程仓库拉取图片到本地。"""
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        if not self._git_sync_enabled:
            await event.send(event.plain_result("Git 同步未启用，请先在配置中开启并填写仓库信息。"))
            return
        await event.send(event.plain_result("正在从远程仓库立即同步图片到本地。"))
        result = await asyncio.to_thread(self._git_sync_from_remote)
        if result.get("busy"):
            await event.send(event.plain_result("已有同步任务正在进行，本次已跳过。"))
            return
        await event.send(event.plain_result(self._format_sync_report(result)))

    @filter.command("同步远程")
    async def cmd_sync_from_remote_alias(self, event: AstrMessageEvent):
        """`/立即同步` 的别名。"""
        await self.cmd_sync_from_remote(event)

    @filter.command("取消推送")
    async def cmd_cancel_push(self, event: AstrMessageEvent):
        """取消正在进行的批量推送操作。"""
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        self._git_push_cancelled = True
        await event.send(
            event.plain_result("已发送取消信号，推送将在当前文件完成后停止。")
        )

    @filter.command("推送本地删除")
    async def cmd_preview_local_deletes(self, event: AstrMessageEvent):
        """预览本地已删除、远程仍存在的图片，不立即执行删除。"""
        await self._handle_preview_local_deletes(event)

    @filter.command("确认推送本地删除")
    async def cmd_confirm_local_deletes(self, event: AstrMessageEvent):
        """确认执行最近一次本地删除预览。"""
        text = self._normalize_command_text(event, "确认推送本地删除")
        match = re.fullmatch(r"/确认推送本地删除(?:\s+(\d+))?", text)
        expected_count = int(match.group(1)) if match and match.group(1) else None
        await self._handle_confirm_local_deletes(event, expected_count)

    @filter.command("取消推送本地删除")
    async def cmd_cancel_local_deletes(self, event: AstrMessageEvent):
        """取消当前账号最近一次远程删除预览。"""
        await self._handle_cancel_local_deletes(event)

    def _remote_delete_preview_key(self, event: AstrMessageEvent) -> str:
        uid, name = self._get_event_actor_identity(event)
        try:
            sender_id = str(event.get_sender_id() or "")
        except Exception:
            sender_id = ""
        origin = str(getattr(event, "unified_msg_origin", "") or "")
        return f"{origin}|{uid or sender_id or name or 'unknown'}"

    @staticmethod
    def _is_remote_gallery_image(git_path: str) -> bool:
        return is_remote_gallery_image_path(git_path, IMAGE_SUFFIXES)

    def _find_remote_delete_candidates(self) -> RemoteDeleteReport | None:
        """查找曾被本地索引记录、当前本地缺失且远程仍存在的图片。"""
        tree = self._git_list_tree()
        if tree is None:
            return None
        with self._hash_index_lock:
            hash_index = dict(self._hash_index)
        gallery_root = self.gallery_root.parent

        def local_exists(git_path: str) -> bool:
            local_path = resolve_gallery_local_path(gallery_root, git_path)
            return local_path is not None and local_path.exists()

        return select_remote_delete_candidates(
            tree,
            hash_index,
            local_exists,
            IMAGE_SUFFIXES,
        )

    def _execute_remote_delete_preview(self, items: list[dict]) -> dict[str, int | bool]:
        result: dict[str, int | bool] = {
            "deleted": 0,
            "failed": 0,
            "skipped": 0,
            "busy": False,
        }
        if not self._sync_lock.acquire(blocking=False):
            result["busy"] = True
            return result
        try:
            tree = self._git_list_tree()
            if tree is None:
                result["failed"] = len(items)
                return result
            remote_images = {
                str(entry.get("path", "")): entry
                for entry in tree
                if self._is_remote_gallery_image(str(entry.get("path", "")))
            }

            for item in items:
                git_path = str(item.get("path", ""))
                preview_sha = str(item.get("sha", ""))
                local_path = self.gallery_root.parent.joinpath(*Path(git_path).parts)
                current = remote_images.get(git_path)

                if local_path.exists():
                    result["skipped"] = int(result["skipped"]) + 1
                    continue
                if current is None:
                    self._forget_file_hash(git_path, save=False)
                    result["skipped"] = int(result["skipped"]) + 1
                    continue

                current_sha = str(current.get("sha", ""))
                if not current_sha or current_sha != preview_sha:
                    result["skipped"] = int(result["skipped"]) + 1
                    continue

                self._sha_cache[git_path] = current_sha
                if self._git_delete_file(git_path, f"Delete locally removed {git_path}"):
                    self._forget_file_hash(git_path, save=False)
                    result["deleted"] = int(result["deleted"]) + 1
                else:
                    result["failed"] = int(result["failed"]) + 1
            self._save_hash_index()
        finally:
            self._sync_lock.release()
        return result

    async def _handle_preview_migration(self, event: AstrMessageEvent, tail: str) -> None:
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限迁移图片。"))
            return
        key = self._remote_delete_preview_key(event)
        if key.endswith("|unknown"):
            await event.send(event.plain_result("无法识别操作用户身份，已拒绝迁移。"))
            return
        try:
            source, target, numbers = parse_migration_request(tail)
            source, target = self._resolve_alias(source), self._resolve_alias(target)
            items = await asyncio.to_thread(self.migration.preview, source, target, numbers)
        except ValueError as exc:
            await event.send(event.plain_result(f"迁移预览失败：{exc}"))
            return
        with self._migration_preview_lock:
            self._migration_previews[key] = {
                "items": items,
                "created_at": time.time(),
                "remote": bool(self.sync.git_sync_enabled),
            }
        selections = "、".join(str(number) for number in numbers[:15])
        if len(numbers) > 15:
            selections += f" 等共 {len(numbers)} 张"
        remote_label = "本地 + GitHub 原子迁移" if self.sync.git_sync_enabled else "仅本地迁移"
        await event.send(event.plain_result(
            f"迁移预览（尚未修改图片）：\n{source} → {target}\n"
            f"编号：{selections}\n数量：{len(items)} 张；方式：{remote_label}\n"
            f"图片编号及扩展名保持不变。请在 5 分钟内发送 /确认迁移图片 {len(items)}，或发送 /取消迁移图片。"
        ))

    async def _handle_confirm_migration(self, event: AstrMessageEvent, count: int | None) -> None:
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限迁移图片。"))
            return
        key = self._remote_delete_preview_key(event)
        with self._migration_preview_lock:
            preview = self._migration_previews.get(key)
            if not preview:
                message = "没有待确认的迁移清单，请先发送 /迁移图片 原分类 目标分类 12,15-17。"
            elif time.time() - preview["created_at"] > 300:
                self._migration_previews.pop(key, None)
                message = "迁移预览已过期，请重新预览。"
            elif count is None or count != len(preview["items"]):
                message = f"确认数量不匹配，请发送 /确认迁移图片 {len(preview['items'])}。"
            elif bool(self.sync.git_sync_enabled) != preview["remote"]:
                self._migration_previews.pop(key, None)
                message = "Git 同步配置已变化，请重新预览后再确认。"
            else:
                message = ""
                # Consume before await: duplicate event routes cannot execute the move twice.
                self._migration_previews.pop(key, None)
        if message:
            await event.send(event.plain_result(message))
            return
        result = await asyncio.to_thread(self.migration.execute, preview["items"])
        if result.get("busy"):
            await event.send(event.plain_result("同步任务正在运行；本次未迁移，请重新预览。"))
        elif result.get("ok"):
            await event.send(event.plain_result(
                f"迁移成功：{result['moved']} 张图片已转入目标分类，编号保持不变；"
                + ("GitHub 已原子提交。" if result.get("remote") else "仅修改本地文件。")
            ))
        else:
            await event.send(event.plain_result(f"迁移失败：{result.get('error', '未知错误')}；如需重试，请重新预览。"))

    async def _handle_cancel_migration(self, event: AstrMessageEvent) -> None:
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限迁移图片。"))
            return
        key = self._remote_delete_preview_key(event)
        with self._migration_preview_lock:
            removed = self._migration_previews.pop(key, None)
        await event.send(event.plain_result("已取消迁移预览。" if removed else "没有待取消的迁移预览。"))

    async def _handle_preview_local_deletes(self, event: AstrMessageEvent) -> None:
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        if not self._git_sync_enabled:
            await event.send(event.plain_result("Git 同步未启用，请先在配置中开启并填写仓库信息。"))
            return

        await event.send(event.plain_result("正在检查本地删除记录，只生成预览，不会立即删除云端图片。"))
        report = await asyncio.to_thread(self._find_remote_delete_candidates)
        if report is None:
            await event.send(event.plain_result("无法读取远程图库，未执行任何删除。"))
            return

        presentation = present_remote_delete_report(
            report,
            preview_limit=REMOTE_DELETE_PREVIEW_LIMIT,
            confirm_ttl_seconds=REMOTE_DELETE_CONFIRM_TTL,
        )

        key = self._remote_delete_preview_key(event)
        if not presentation.cache_items:
            with self._remote_delete_preview_lock:
                self._remote_delete_previews.pop(key, None)
            await event.send(event.plain_result(presentation.message))
            return

        with self._remote_delete_preview_lock:
            self._remote_delete_previews[key] = {
                "created_at": time.time(),
                "items": list(presentation.cache_items),
            }
        await event.send(event.plain_result(presentation.message))

    async def _handle_confirm_local_deletes(self, event: AstrMessageEvent, expected_count) -> None:
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        if not self._git_sync_enabled:
            await event.send(event.plain_result("Git 同步未启用，请先在配置中开启并填写仓库信息。"))
            return

        key = self._remote_delete_preview_key(event)
        with self._remote_delete_preview_lock:
            preview = self._remote_delete_previews.get(key)
        if not preview:
            await event.send(event.plain_result("没有待确认的删除清单，请先发送 /推送本地删除。"))
            return

        items = list(preview.get("items") or [])
        if time.time() - float(preview.get("created_at", 0)) > REMOTE_DELETE_CONFIRM_TTL:
            with self._remote_delete_preview_lock:
                self._remote_delete_previews.pop(key, None)
            await event.send(event.plain_result("删除清单已过期，请重新发送 /推送本地删除 获取最新预览。"))
            return
        if expected_count is None or int(expected_count) != len(items):
            await event.send(
                event.plain_result(f"确认数量不匹配。请发送：/确认推送本地删除 {len(items)}")
            )
            return

        result = await asyncio.to_thread(self._execute_remote_delete_preview, items)
        if result.get("busy"):
            await event.send(event.plain_result("当前有同步任务正在运行，删除清单仍然保留，请稍后再次确认。"))
            return
        with self._remote_delete_preview_lock:
            self._remote_delete_previews.pop(key, None)
        await event.send(
            event.plain_result(
                f"本地删除推送完成：云端删除 {result.get('deleted', 0)} 张，"
                f"状态变化跳过 {result.get('skipped', 0)} 张，失败 {result.get('failed', 0)} 张。"
            )
        )

    async def _handle_cancel_local_deletes(self, event: AstrMessageEvent) -> None:
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        key = self._remote_delete_preview_key(event)
        with self._remote_delete_preview_lock:
            removed = self._remote_delete_previews.pop(key, None)
        await event.send(
            event.plain_result("已取消本地删除推送清单。" if removed else "当前没有待确认的删除清单。")
        )

    @filter.command("看全部", alias={"看所有", "查看全部", "查看所有", "看看全部", "看看所有"})
    async def cmd_view_all(self, event: AstrMessageEvent):
        """注册 `/看全部` 命令并展示分类总览（需要带参数）。"""
        text = self._event_gallery_command_text(event)
        action = self._parse_action(text)
        if action and action[0] == "view_all_category":
            await self._handle_view_all_category(event, str(action[1]))

    @filter.command("查看画廊")
    async def cmd_view_gallery(self, event: AstrMessageEvent):
        """注册 `/查看画廊` 命令，等同于 `/分类列表`。"""
        await self._handle_list_categories(event)

    @filter.command("画廊帮助详细")
    async def cmd_gallery_help_detailed(self, event: AstrMessageEvent):
        """注册 `/画廊帮助详细` 命令，展示完整命令说明。"""
        await self._send_help_response(event, detailed=True)

    @filter.command("画廊帮助")
    async def cmd_gallery_help(self, event: AstrMessageEvent):
        """注册 `/画廊帮助` 命令，展示新手速览。"""
        await self._send_help_response(event)

    @filter.command("图库帮助")
    async def cmd_gallery_help_alias(self, event: AstrMessageEvent):
        """注册 `/图库帮助` 命令，兼容旧命令并展示新手速览。"""
        await self.cmd_gallery_help(event)

    @filter.command("昵称列表")
    async def cmd_alias_list(self, event: AstrMessageEvent):
        """注册 `/昵称列表` 命令，以图片形式展示当前分类昵称映射。"""
        if not self.category_aliases:
            yield event.plain_result("当前没有设置任何分类昵称。")
            return
        img_path = await self._build_aliases_image()
        if img_path:
            yield event.image_result(str(img_path))
        else:
            lines = [f"{alias} → {cat}" for alias, cat in sorted(self.category_aliases.items(), key=lambda x: x[1].lower())]
            yield event.plain_result("分类昵称映射：\n" + "\n".join(lines))

    async def _api_get_aliases(self):
        from quart import jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        entries = [f"{alias}={cat}" for alias, cat in self.category_aliases.items()]
        return jsonify({"aliases": entries})

    async def _api_save_aliases(self):
        from quart import request, jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        data = await request.get_json()
        entries = data.get("aliases", [])
        parsed = self._parse_aliases(entries)
        sorted_items = sorted(parsed.items(), key=lambda item: item[1].lower())
        self.category_aliases = dict(sorted_items)
        self.config["category_aliases"] = [f"{k}={v}" for k, v in sorted_items]
        self.config.save_config()
        return jsonify({"ok": True})

    async def _api_get_categories(self):
        from quart import jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        cats = []
        if self.gallery_root.exists():
            cats = sorted(
                [
                    p.name
                    for p in self.gallery_root.iterdir()
                    if p.is_dir()
                    and p.name != "generated"
                    and resolve_gallery_category_dir(self.gallery_root, p.name)
                    is not None
                ],
                key=lambda s: s.lower(),
            )
        return jsonify({"categories": cats})

    async def _api_delete_category(self):
        from quart import request, jsonify
        actor = _authenticated_web_username()
        if not actor:
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"ok": False, "error": "JSON 参数无效"}), 400
        action = body.get("action")
        if action == "preview":
            result = await asyncio.to_thread(
                self.category_deletion.preview, actor, body.get("category")
            )
        elif action == "confirm":
            result = await asyncio.to_thread(
                self.category_deletion.confirm, actor,
                body.get("ticket"), body.get("confirm_name", "")
            )
        else:
            return jsonify({"ok": False, "error": "无效的分类删除操作"}), 400
        return jsonify(result)

    async def _api_category_images(self):
        from quart import request, jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403

        scope_all = request.args.get("scope", "") == "all"
        category = request.args.get("category", "").strip()
        requested_sort = request.args.get("sort")
        sort_mode = str(requested_sort or "index_asc").strip()
        try:
            page = max(1, int(request.args.get("page", 1)))
            per_page = max(1, min(50, int(request.args.get("per_page", 20))))
        except (ValueError, TypeError):
            return jsonify({"error": "page 和 per_page 必须是整数"}), 400

        if not scope_all and not category:
            return jsonify({"error": "缺少 category 参数"}), 400

        if scope_all:
            category_dirs = [
                safe for folder in self.gallery_root.iterdir()
                if folder.is_dir() and folder.name != "generated"
                for safe in [resolve_gallery_category_dir(self.gallery_root, folder.name)]
                if safe is not None and safe.is_dir()
            ] if self.gallery_root.exists() else []
        else:
            safe = resolve_gallery_category_dir(self.gallery_root, category)
            if safe is None:
                return jsonify({"error": "invalid category"}), 400
            category_dirs = [safe] if safe.exists() else []

        items = []
        for category_dir in category_dirs:
            for path in category_dir.iterdir():
                safe_path = resolve_gallery_image_path(
                    self.gallery_root, category_dir.name, path.name
                )
                if safe_path is None or not _is_image_file(safe_path):
                    continue
                try:
                    local_mtime = safe_path.stat().st_mtime
                except OSError:
                    continue
                items.append((category_dir.name, safe_path, local_mtime))
        ordered = sort_gallery_images(items, sort_mode)
        total = len(ordered)
        start = (page - 1) * per_page
        if requested_sort is None and not scope_all:
            # Preserve the original lightweight response for older WebUI clients.
            images = [{"name": path.name} for _, path, _ in ordered[start:start + per_page]]
        else:
            images = [
                {"name": path.name, "category": cat, "mtime": mtime}
                for cat, path, mtime in ordered[start:start + per_page]
            ]
        return jsonify({
            "images": images, "total": total, "page": page, "per_page": per_page,
            "category": category if not scope_all else "",
            "scope": "all" if scope_all else "category",
        })

    def _cache_api_similar_upload(
        self,
        *,
        category: str,
        suffix: str,
        image_bytes: bytes,
        fingerprint: ImageFingerprint,
    ) -> str:
        token = secrets.token_urlsafe(24)
        with self._pending_api_similar_upload_lock:
            now = time.time()
            expired = [
                key
                for key, value in self._pending_api_similar_uploads.items()
                if now - float(value.get("created_at", 0)) > SIMILAR_UPLOAD_CONFIRM_TTL
            ]
            for key in expired:
                self._pending_api_similar_uploads.pop(key, None)
            self._pending_api_similar_uploads[token] = {
                "created_at": now,
                "category": category,
                "suffix": suffix,
                "image_bytes": image_bytes,
                "fingerprint": fingerprint,
            }
        return token

    def _get_api_similar_upload(self, token: str) -> dict | None:
        if not token:
            return None
        with self._pending_api_similar_upload_lock:
            pending = self._pending_api_similar_uploads.get(token)
            if pending is None:
                return None
            if time.time() - float(pending.get("created_at", 0)) > SIMILAR_UPLOAD_CONFIRM_TTL:
                self._pending_api_similar_uploads.pop(token, None)
                return None
            return dict(pending)

    def _forget_api_similar_upload(self, token: str) -> None:
        with self._pending_api_similar_upload_lock:
            self._pending_api_similar_uploads.pop(token, None)

    async def _force_api_similar_upload(
        self, category: str, force_token: str
    ) -> tuple[dict, int]:
        pending = self._get_api_similar_upload(force_token)
        if pending is None:
            return {"ok": False, "error": "相似图片确认已过期，请重新选择图片上传"}, 410
        if str(pending.get("category", "")) != category:
            return {"ok": False, "error": "相似图片确认与当前分类不匹配"}, 400
        category_dir = resolve_gallery_category_dir(self.gallery_root, category)
        if category_dir is None:
            return {"ok": False, "error": "invalid category"}, 400
        category_dir.mkdir(parents=True, exist_ok=True)

        remote_checked, remote_records, remote_max_index = await asyncio.to_thread(
            self._prepare_remote_upload_guard, category
        )
        if not remote_checked:
            return {"ok": False, "error": "远程查重失败，本次强制上传未执行"}, 503

        target, decision = self._store_unique_image(
            category_dir,
            category,
            str(pending["suffix"]),
            bytes(pending["image_bytes"]),
            remote_records=remote_records,
            remote_checked=True,
            min_index=remote_max_index + 1,
            force_similar=True,
            fingerprint=pending["fingerprint"],
        )
        if target is None:
            self._forget_api_similar_upload(force_token)
            return {
                "ok": True,
                "count": 0,
                "files": [],
                "rejected": [self._upload_decision_json(decision)],
            }, 200

        committed = await asyncio.to_thread(
            self._push_staged_upload_transaction, [target], category
        )
        if not committed:
            return {"ok": False, "error": "远程上传或感知索引更新失败，已执行一致性补偿，请立即同步核对状态"}, 502
        self._forget_api_similar_upload(force_token)
        return {"ok": True, "count": 1, "files": [target.name], "rejected": []}, 200

    @staticmethod
    def _upload_decision_json(decision: IndexedUploadDecision) -> dict:
        return _serialize_upload_decision_impl(decision)

    async def _api_upload_images(self):
        from quart import request, jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        try:
            data = await request.get_json()
            category = str(data.get("category", "")).strip()
            images = data.get("images", [])
            force_token = str(data.get("force_token", "")).strip()
            if not category:
                return jsonify({"ok": False, "error": "请选择分类"}), 400
            category = _sanitize_component(category)
            if force_token:
                payload, status = await self._force_api_similar_upload(category, force_token)
                return jsonify(payload), status
            if not images:
                return jsonify({"ok": False, "error": "请选择要上传的图片"}), 400
            try:
                validated_images = decode_upload_image_batch(
                    images, max_count=UPLOAD_BATCH_MAX
                )
            except UploadPayloadTooLarge as exc:
                return jsonify({"ok": False, "error": str(exc)}), 413
            except ValueError as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
            category_dir = resolve_gallery_category_dir(self.gallery_root, category)
            if category_dir is None:
                return jsonify({"ok": False, "error": "invalid category"}), 400
            category_dir.mkdir(parents=True, exist_ok=True)
            remote_checked, remote_records, remote_max_index = await asyncio.to_thread(
                self._prepare_remote_upload_guard, category
            )
            if not remote_checked:
                return jsonify({"ok": False, "error": "远程查重失败，为避免重复，本次未上传"}), 503

            uploaded: list[str] = []
            staged_paths: list[Path] = []
            rejected: list[dict] = []
            batch_candidates = [
                (validated.extension, validated.content)
                for _, validated in validated_images
            ]
            outcomes = self._store_unique_image_batch(
                category_dir,
                category,
                batch_candidates,
                remote_records=remote_records,
                remote_checked=True,
                min_index=remote_max_index + 1,
            )
            for (name, validated), (target, decision) in zip(
                validated_images, outcomes
            ):
                image_bytes = validated.content
                ext = validated.extension
                if target is None:
                    detail = self._upload_decision_json(decision)
                    detail["name"] = name
                    if decision.reason == "similar":
                        detail["force_token"] = self._cache_api_similar_upload(
                            category=category,
                            suffix=ext,
                            image_bytes=image_bytes,
                            fingerprint=decision.fingerprint,
                        )
                    rejected.append(detail)
                    continue
                staged_paths.append(target)

            if staged_paths:
                committed = await asyncio.to_thread(
                    self._push_staged_upload_transaction, staged_paths, category
                )
                if not committed:
                    return jsonify({"ok": False, "error": "远程上传事务失败，已执行一致性补偿，请立即同步核对状态", "files": []}), 502
                uploaded = [path.name for path in staged_paths]
            return jsonify({"ok": True, "count": len(uploaded), "files": uploaded, "rejected": rejected})
        except Exception as exc:
            logger.error(f"上传API错误: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    def _fast_upload_remote_max_index(self) -> int:
        """Read only global numbering metadata; never compare image contents."""
        if not self._git_sync_enabled:
            return 0
        if self.remote.platform() == "github":
            raw = self.remote.get_file(GALLERY_INDEX_PATH)
            if raw is None:
                raise RuntimeError("无法读取远端编号索引，快速上传未执行")
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("远端编号索引格式错误")
            if str(payload.get("algorithm", "")) != GALLERY_INDEX_ALGORITHM:
                raise ValueError("远端索引算法不匹配")
            number = payload.get("max_index")
            if isinstance(number, bool) or not isinstance(number, int) or number < 0:
                raise ValueError("远端全局编号无效")
            return number

        # Gitee does not support the atomic GitHub manifest transaction.
        # Only inspect remote filenames to avoid reusing a numeric id.
        tree = self.remote.list_tree()
        if tree is None:
            raise RuntimeError("无法读取远端文件编号，快速上传未执行")
        max_index = 0
        for entry in tree:
            if not isinstance(entry, dict):
                continue
            path = str(entry.get("path", ""))
            parts = Path(path).parts
            if len(parts) != 3 or parts[0] != "gallery":
                continue
            if Path(path).suffix.lower() not in IMAGE_SUFFIXES:
                continue
            if Path(path).stem.isdecimal():
                max_index = max(max_index, int(Path(path).stem))
        return max_index

    async def _api_fast_upload_images(self):
        """WebUI-only opt-in upload: skip exact/perceptual duplicate rejection."""
        from quart import request, jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        try:
            data = await request.get_json()
            if not isinstance(data, dict):
                return jsonify({"ok": False, "error": "请求数据格式错误"}), 400
            category = str(data.get("category", "")).strip()
            if not category:
                return jsonify({"ok": False, "error": "请选择分类"}), 400
            category = _sanitize_component(category)
            images = data.get("images", [])
            if not images:
                return jsonify({"ok": False, "error": "请选择要上传的图片"}), 400
            try:
                validated = decode_upload_image_batch(
                    images, max_count=UPLOAD_BATCH_MAX
                )
            except UploadPayloadTooLarge as exc:
                return jsonify({"ok": False, "error": str(exc)}), 413
            except ValueError as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
            category_dir = resolve_gallery_category_dir(self.gallery_root, category)
            if category_dir is None:
                return jsonify({"ok": False, "error": "invalid category"}), 400

            # This remote read is only to reserve collision-free global
            # numbers, not to download/compare any existing images.
            try:
                remote_max = await asyncio.to_thread(self._fast_upload_remote_max_index)
            except (OSError, RuntimeError, ValueError, TypeError) as exc:
                logger.warning(f"[Gallery] 快速上传编号预检失败: {exc}")
                return jsonify({"ok": False, "error": "远端编号索引不可用，未上传任何图片"}), 503

            category_dir.mkdir(parents=True, exist_ok=True)
            candidates = [(item.extension, item.content) for _, item in validated]
            staged = await asyncio.to_thread(
                self.store.store_fast_image_batch,
                category_dir, category, candidates,
                min_index=remote_max + 1,
            )
            if staged:
                committed = await asyncio.to_thread(
                    self._push_staged_upload_transaction, staged, category
                )
                if not committed:
                    return jsonify({
                        "ok": False,
                        "error": "快速上传远程提交失败，已启动一致性补偿，请核对同步状态",
                        "files": [],
                    }), 502
            return jsonify({
                "ok": True,
                "count": len(staged),
                "files": [path.name for path in staged],
                "mode": "fast",
            })
        except Exception as exc:
            logger.error(f"[Gallery] 快速上传 API 错误: {type(exc).__name__}: {exc}")
            return jsonify({"ok": False, "error": "快速上传失败，请检查服务日志"}), 500

    async def _api_category_image(self):
        from quart import request, jsonify
        import base64 as b64mod
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        category = request.args.get("category", "").strip()
        name = request.args.get("name", "").strip()
        if not category or not name:
            return jsonify({"error": "missing params"}), 400
        img_path = resolve_gallery_image_path(self.gallery_root, category, name)
        if img_path is None:
            return jsonify({"error": "invalid path"}), 400
        if not img_path.exists() or not _is_image_file(img_path):
            return jsonify({"error": "not found"}), 404
        suffix = img_path.suffix.lower()
        ct = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}.get(suffix, "image/png")
        data = b64mod.b64encode(img_path.read_bytes()).decode()
        return jsonify({"image": data, "content_type": ct})

    async def _api_category_thumbnail(self):
        from quart import request, jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        category = request.args.get("category", "").strip()
        name = request.args.get("name", "").strip()
        if not category or not name:
            return jsonify({"ok": False, "error": "缺少分类或图片名称"}), 400
        image_path = resolve_gallery_image_path(self.gallery_root, category, name)
        if image_path is None:
            return jsonify({"ok": False, "error": "invalid path"}), 400
        if not image_path.exists() or not _is_image_file(image_path):
            return jsonify({"ok": False, "error": "图片不存在"}), 404
        try:
            thumbnail = await asyncio.to_thread(make_gallery_thumbnail, image_path)
        except (OSError, ValueError) as exc:
            logger.warning(f"[Gallery] 缩略图生成失败: {type(exc).__name__}")
            return jsonify({"ok": False, "error": "该图片无法生成缩略图"}), 422
        return jsonify({
            "image": b64mod.b64encode(thumbnail).decode("ascii"),
            "content_type": "image/jpeg",
        })

    async def _api_delete_image(self):
        from quart import request, jsonify
        if not _is_authenticated_web_request():
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        data = await request.get_json()
        category = data.get("category", "").strip()
        name = data.get("name", "").strip()
        if not category or not name:
            return jsonify({"ok": False, "error": "参数不完整"})
        img_path = resolve_gallery_image_path(self.gallery_root, category, name)
        if img_path is None:
            return jsonify({"ok": False, "error": "invalid path"}), 400
        if not img_path.exists() or not _is_image_file(img_path):
            return jsonify({"ok": False, "error": "文件不存在"})
        if not await self._delete_image_consistently(img_path, category):
            return jsonify({"ok": False, "error": "远程删除失败，本地文件已保留"}), 502
        return jsonify({"ok": True})

    async def _api_move_images(self):
        from quart import request, jsonify
        actor = _authenticated_web_username()
        if not actor:
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        data = await request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"ok": False, "error": "JSON 请求格式无效"}), 400
        action = data.get("action")
        if action == "preview":
            result = await asyncio.to_thread(
                self.web_migration.preview,
                actor, data.get("source"), data.get("target"), data.get("names"),
            )
        elif action == "confirm":
            result = await asyncio.to_thread(
                self.web_migration.confirm, actor, data.get("ticket"),
            )
        elif action == "cancel":
            result = self.web_migration.cancel(actor, data.get("ticket"))
        else:
            return jsonify({"ok": False, "error": "不支持的迁移操作"}), 400
        return jsonify(result)

    async def _api_sync_conflicts(self):
        from quart import jsonify
        actor = _authenticated_web_username()
        if not actor:
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        result = await asyncio.to_thread(
            self.sync_conflict_manager.list_conflicts, actor
        )
        result = dict(result)
        status = int(result.pop("status", 200))
        return jsonify(result), status

    async def _api_sync_conflict_preview(self):
        from quart import request, jsonify
        actor = _authenticated_web_username()
        if not actor:
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        ticket = request.args.get("ticket", "").strip()
        result = await asyncio.to_thread(
            self.sync_conflict_manager.preview, actor, ticket
        )
        result = dict(result)
        status = int(result.pop("status", 200))
        if not result.get("ok"):
            return jsonify(result), status
        for side in ("local", "remote"):
            payload = dict(result[side])
            image_bytes = payload.get("image")
            payload["image"] = (
                b64mod.b64encode(image_bytes).decode("ascii")
                if isinstance(image_bytes, (bytes, bytearray)) else None
            )
            result[side] = payload
        return jsonify(result), status

    async def _api_sync_conflict_history(self):
        from quart import jsonify
        actor = _authenticated_web_username()
        if not actor:
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        result = await asyncio.to_thread(
            self.sync_conflict_manager.list_history, actor
        )
        result = dict(result)
        status = int(result.pop("status", 200))
        return jsonify(result), status

    async def _api_resolve_sync_conflict(self):
        from quart import request, jsonify
        actor = _authenticated_web_username()
        if not actor:
            return jsonify({"ok": False, "error": "unauthorized"}), 403
        body = await request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify({"ok": False, "error": "JSON 参数无效"}), 400
        result = await asyncio.to_thread(
            self.sync_conflict_manager.resolve,
            actor,
            body.get("ticket", ""),
            body.get("action", ""),
            body.get("confirmation", ""),
        )
        result = dict(result)
        status = int(result.pop("status", 200))
        return jsonify(result), status

    def _check_upload_token(self, token: str) -> bool:
        expected = str(self.config.get("upload_token", "")).strip()
        if not expected:
            return False
        return secrets.compare_digest(str(token), expected)

    async def _api_pub_categories(self):
        from quart import request, jsonify
        token = request.args.get("token", "").strip()
        if not self._check_upload_token(token):
            return jsonify({"ok": False, "error": "密钥错误"}), 403
        cats = []
        if self.gallery_root.exists():
            cats = sorted(
                [
                    p.name
                    for p in self.gallery_root.iterdir()
                    if p.is_dir()
                    and p.name != "generated"
                    and resolve_gallery_category_dir(self.gallery_root, p.name)
                    is not None
                ],
                key=lambda s: s.lower(),
            )
        return jsonify({"ok": True, "categories": cats})

    async def _api_pub_upload(self):
        from quart import request, jsonify
        try:
            data = await request.get_json()
            expected_token = str(self.config.get("upload_token", "")).strip()
            if not expected_token:
                return jsonify({"ok": False, "error": "公开上传未启用"}), 403
            token = str(data.get("token", ""))
            if not self._check_upload_token(token):
                return jsonify({"ok": False, "error": "密钥错误"}), 403
            category = str(data.get("category", "")).strip()
            images = data.get("images", [])
            force_token = str(data.get("force_token", "")).strip()
            if not category:
                return jsonify({"ok": False, "error": "请选择分类"}), 400
            category = _sanitize_component(category)
            if force_token:
                payload, status = await self._force_api_similar_upload(category, force_token)
                return jsonify(payload), status
            if not images:
                return jsonify({"ok": False, "error": "请选择要上传的图片"}), 400
            try:
                validated_images = decode_upload_image_batch(
                    images, max_count=UPLOAD_BATCH_MAX
                )
            except UploadPayloadTooLarge as exc:
                return jsonify({"ok": False, "error": str(exc)}), 413
            except ValueError as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
            category_dir = resolve_gallery_category_dir(self.gallery_root, category)
            if category_dir is None:
                return jsonify({"ok": False, "error": "invalid category"}), 400
            category_dir.mkdir(parents=True, exist_ok=True)
            remote_checked, remote_records, remote_max_index = await asyncio.to_thread(
                self._prepare_remote_upload_guard, category
            )
            if not remote_checked:
                return jsonify({"ok": False, "error": "远程查重失败，为避免重复，本次未上传"}), 503

            uploaded: list[str] = []
            staged_paths: list[Path] = []
            rejected: list[dict] = []
            batch_candidates = [
                (validated.extension, validated.content)
                for _, validated in validated_images
            ]
            outcomes = self._store_unique_image_batch(
                category_dir,
                category,
                batch_candidates,
                remote_records=remote_records,
                remote_checked=True,
                min_index=remote_max_index + 1,
            )
            for (name, validated), (target, decision) in zip(
                validated_images, outcomes
            ):
                image_bytes = validated.content
                ext = validated.extension
                if target is None:
                    detail = self._upload_decision_json(decision)
                    detail["name"] = name
                    if decision.reason == "similar":
                        detail["force_token"] = self._cache_api_similar_upload(
                            category=category,
                            suffix=ext,
                            image_bytes=image_bytes,
                            fingerprint=decision.fingerprint,
                        )
                    rejected.append(detail)
                    continue
                staged_paths.append(target)

            if staged_paths:
                committed = await asyncio.to_thread(
                    self._push_staged_upload_transaction, staged_paths, category
                )
                if not committed:
                    return jsonify({"ok": False, "error": "远程上传事务失败，已执行一致性补偿，请立即同步核对状态", "files": []}), 502
                uploaded = [path.name for path in staged_paths]
            return jsonify({"ok": True, "count": len(uploaded), "files": uploaded, "rejected": rejected})
        except Exception as exc:
            logger.error(f"公开上传API错误: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    def _resolve_view_command_mode(self) -> str:
        return resolve_view_command_mode(self.config)

    def _resolve_view_all_collage_compress(self) -> bool:
        return resolve_view_all_collage_compress(self.config)

    def _resolve_view_all_collage_scale(self) -> float:
        return resolve_view_all_collage_scale(self.config)

    def _cloud_gallery_url(self) -> str:
        return resolve_cloud_gallery_url(self.config)

    def _build_cloud_gallery_help_text(self) -> str | None:
        """构建帮助命令附加文字；可在插件配置中关闭或自定义。"""
        if not coerce_strict_bool(self.config.get("cloud_gallery_help_text_enabled", True)):
            return None
        url = self._cloud_gallery_url()
        if not url:
            return None
        template = str(
            self.config.get(
                "cloud_gallery_help_text",
                "云端图库小入口也准备好啦：\\n{url}\\n\\n点开就能在浏览器里查看图库、翻找表情包，也可以批量上传、整理和删除图片；Bot 不在线时，也能先把新表情包放进云端仓库。\\n\\n图库会做去重和编号续号，很适合一次收拾一大包图。Airi 很需要大家一起投喂/提供表情包，让图库慢慢变得更好用。上传需要密钥，如果想帮忙补图，可以私聊bot获取。",
            )
        )
        if not template.strip():
            return None
        return template.replace("{url}", url)

    # ──────────────────────────────────────────────
    # Git 远程仓库同步
    # ──────────────────────────────────────────────

    def _validate_git_config(self) -> None:
        """检查 Git 同步所需的配置是否完整，结果写入 self._git_sync_enabled。"""
        if not coerce_strict_bool(self.config.get("git_sync_enabled", False)):
            self._git_sync_enabled = False
            return
        platform = str(self.config.get("git_platform", "github")).strip().lower()
        owner = str(self.config.get("git_repo_owner", "")).strip()
        repo = str(self.config.get("git_repo_name", "")).strip()
        token = str(self.config.get("git_token", "")).strip()
        if platform not in ("github", "gitee"):
            logger.warning("[Git Sync] git_platform 必须是 github 或 gitee，已禁用同步。")
            self._git_sync_enabled = False
            return
        if not owner or not repo or not token:
            logger.warning("[Git Sync] git_repo_owner / git_repo_name / git_token 未填写，已禁用同步。")
            self._git_sync_enabled = False
            return
        self._git_sync_enabled = True
        logger.info(f"[Git Sync] 已启用，平台={platform} 仓库={owner}/{repo}")

    @property
    def _sync_lock(self):
        sync = self.__dict__.get("sync")
        if sync is not None:
            return sync.sync_lock
        lock = self.__dict__.get("_sync_lock")
        if lock is None:
            lock = threading.Lock()
            self.__dict__["_sync_lock"] = lock
        return lock

    @_sync_lock.setter
    def _sync_lock(self, value) -> None:
        sync = self.__dict__.get("sync")
        if sync is not None:
            sync.sync_lock = value
        else:
            self.__dict__["_sync_lock"] = value

    @property
    def _git_mutation_lock(self):
        sync = self.__dict__.get("sync")
        if sync is not None:
            return sync.mutation_lock
        lock = self.__dict__.get("_git_mutation_lock")
        if lock is None:
            lock = threading.RLock()
            self.__dict__["_git_mutation_lock"] = lock
        return lock

    @_git_mutation_lock.setter
    def _git_mutation_lock(self, value) -> None:
        sync = self.__dict__.get("sync")
        if sync is not None:
            sync.mutation_lock = value
            if self.__dict__.get("remote") is not None:
                self.remote.mutation_lock = value
        else:
            self.__dict__["_git_mutation_lock"] = value

    @property
    def _shutdown_event(self):
        sync = self.__dict__.get("sync")
        if sync is not None:
            return sync.shutdown_event
        event = self.__dict__.get("_shutdown_event")
        if event is None:
            event = threading.Event()
            self.__dict__["_shutdown_event"] = event
        return event

    @_shutdown_event.setter
    def _shutdown_event(self, value) -> None:
        sync = self.__dict__.get("sync")
        if sync is not None:
            sync.shutdown_event = value
        else:
            self.__dict__["_shutdown_event"] = value

    @property
    def _sync_timer(self):
        sync = self.__dict__.get("sync")
        if sync is not None:
            return sync.sync_timer
        return self.__dict__.get("_sync_timer")

    @_sync_timer.setter
    def _sync_timer(self, value) -> None:
        sync = self.__dict__.get("sync")
        if sync is not None:
            sync.sync_timer = value
        else:
            self.__dict__["_sync_timer"] = value

    @property
    def _startup_sync_thread(self):
        sync = self.__dict__.get("sync")
        if sync is not None:
            return sync.startup_sync_thread
        return self.__dict__.get("_startup_sync_thread")

    @_startup_sync_thread.setter
    def _startup_sync_thread(self, value) -> None:
        sync = self.__dict__.get("sync")
        if sync is not None:
            sync.startup_sync_thread = value
        else:
            self.__dict__["_startup_sync_thread"] = value

    @property
    def _git_sync_enabled(self) -> bool:
        sync = self.__dict__.get("sync")
        if sync is not None:
            return sync.git_sync_enabled
        return bool(self.__dict__.get("_git_sync_enabled", False))

    @_git_sync_enabled.setter
    def _git_sync_enabled(self, value: bool) -> None:
        sync = self.__dict__.get("sync")
        if sync is not None:
            sync.set_sync_enabled(bool(value))
        else:
            self.__dict__["_git_sync_enabled"] = bool(value)

    @property
    def _git_push_cancelled(self) -> bool:
        sync = self.__dict__.get("sync")
        if sync is not None:
            return sync.git_push_cancelled
        return bool(self.__dict__.get("_git_push_cancelled", False))

    @_git_push_cancelled.setter
    def _git_push_cancelled(self, value: bool) -> None:
        sync = self.__dict__.get("sync")
        if sync is not None:
            if value:
                sync.cancel_push()
            else:
                sync.reset_push_cancelled()
        else:
            self.__dict__["_git_push_cancelled"] = bool(value)

    def _remote_service(self) -> GalleryRemote:
        remote = self.__dict__.get("remote")
        if remote is not None:
            return remote
        mutation_lock = self.__dict__.get("_git_mutation_lock")
        if mutation_lock is None:
            mutation_lock = threading.RLock()
            self.__dict__["_git_mutation_lock"] = mutation_lock
        remote = GalleryRemote(
            getattr(self, "config", {}) or {},
            logger=logger,
            mutation_lock=mutation_lock,
            set_sync_enabled=lambda enabled: setattr(
                self, "_git_sync_enabled", bool(enabled)
            ),
            request_state=_GIT_REQUEST_STATE,
        )
        remote.sha_cache = self.__dict__.pop("_compat_sha_cache", {})
        remote.ref_update_outcome = self.__dict__.pop(
            "_compat_git_ref_update_outcome", None
        )
        self.__dict__["remote"] = remote
        return remote

    @property
    def _sha_cache(self) -> dict[str, str]:
        remote = self.__dict__.get("remote")
        if remote is not None:
            return remote.sha_cache
        return self.__dict__.setdefault("_compat_sha_cache", {})

    @_sha_cache.setter
    def _sha_cache(self, value: dict[str, str]) -> None:
        remote = self.__dict__.get("remote")
        if remote is not None:
            remote.sha_cache = value
        else:
            self.__dict__["_compat_sha_cache"] = value

    @property
    def _git_ref_update_outcome(self) -> str | None:
        remote = self.__dict__.get("remote")
        if remote is not None:
            return remote.ref_update_outcome
        return self.__dict__.get("_compat_git_ref_update_outcome")

    @_git_ref_update_outcome.setter
    def _git_ref_update_outcome(self, value: str | None) -> None:
        remote = self.__dict__.get("remote")
        if remote is not None:
            remote.ref_update_outcome = value
        else:
            self.__dict__["_compat_git_ref_update_outcome"] = value

    def _git_platform(self) -> str:
        return self._remote_service().platform()

    def _git_owner(self) -> str:
        return self._remote_service().owner()

    def _git_repo(self) -> str:
        return self._remote_service().repo()

    def _git_branch(self) -> str:
        return self._remote_service().branch()

    def _git_token(self) -> str:
        return self._remote_service().token()

    def _git_api_base(self) -> str:
        return self._remote_service().api_base()

    def _git_headers(self) -> dict:
        return self._remote_service().headers()

    def _git_auth_params(self) -> dict:
        return self._remote_service().auth_params()

    def _git_request(
        self,
        method: str,
        url: str,
        json_body: dict | None = None,
        params: dict | None = None,
        timeout: int = 30,
        disable_on_auth_failure: bool = True,
    ) -> tuple[int, dict | None]:
        return self._remote_service().request(
            method,
            url,
            json_body=json_body,
            params=params,
            timeout=timeout,
            disable_on_auth_failure=disable_on_auth_failure,
        )

    def _git_list_tree(self) -> list[dict] | None:
        return self._remote_service().list_tree()

    def _git_list_tree_at(self, tree_sha: str) -> list[dict] | None:
        return self._remote_service().list_tree_at(tree_sha)

    def _ensure_perceptual_index(self) -> None:
        """Compatibility delegate; GalleryStore owns local perceptual index repair."""
        return self.store.ensure_perceptual_index()

    def _indexed_local_images(self) -> tuple[IndexedImage, ...]:
        """Compatibility delegate; GalleryStore owns active local indexed images."""
        return self.store.indexed_local_images()

    def _gallery_manifest_payload(self, category: str | None = None) -> dict:
        if category:
            self.store.ensure_perceptual_index_for_category(category)
        else:
            self._ensure_perceptual_index()
        with self._hash_index_lock:
            files = {
                path: {"perceptual_hash": str(entry.get("perceptual_hash", ""))}
                for path, entry in self._hash_index.items()
                if isinstance(entry, dict)
                and (not category or str(path).startswith(f"gallery/{category}/"))
                and str(entry.get("perceptual_hash", "")).strip()
                and Path(path).suffix.lower() in IMAGE_SUFFIXES
            }
        return {
            "version": 1,
            "algorithm": GALLERY_INDEX_ALGORITHM,
            "max_index": self.store.current_max_index(),
            "files": files,
        }

    def _publish_gallery_manifest(self) -> bool:
        if not self._git_sync_enabled:
            return True
        payload = json.dumps(
            self._gallery_manifest_payload(),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        uploaded, _ = self._git_put_file(
            GALLERY_INDEX_PATH,
            payload,
            "Update gallery perceptual index",
        )
        return uploaded

    def _read_remote_perceptual_manifest(
        self, tree: list[dict]
    ) -> tuple[bool, dict[str, str]]:
        remote_images = {
            str(entry.get("path", ""))
            for entry in tree
            if self._is_remote_gallery_image(str(entry.get("path", "")))
            and len(Path(str(entry.get("path", ""))).parts) == 3
        }
        manifest_present = any(
            str(entry.get("path", "")) == GALLERY_INDEX_PATH for entry in tree
        )
        manifest: dict[str, str] = {}
        if manifest_present:
            raw = self._git_get_file(GALLERY_INDEX_PATH)
            if raw is None:
                return False, {}
            try:
                manifest = normalize_perceptual_manifest(json.loads(raw.decode("utf-8")))
            except Exception as exc:
                logger.warning(f"[Gallery] 远程感知索引解析失败：{exc}")
                return False, {}

        stale = sorted(path for path in manifest if path not in remote_images)
        if stale:
            manifest = {
                path: phash for path, phash in manifest.items() if path in remote_images
            }

        missing = sorted(path for path in remote_images if not manifest.get(path))
        if not missing and not stale:
            return True, manifest

        # Reuse synchronized local files to fill missing hashes. Stale entries are
        # removed at the same time so the manifest converges to the remote tree.
        local_records = {record.path: record for record in self._indexed_local_images()}
        for path in missing:
            record = local_records.get(path)
            if record is None or not record.perceptual_hash:
                logger.warning(
                    f"[Gallery] 远程图片 {path} 尚未同步到本地，无法安全建立感知索引。"
                )
                return False, {}
            manifest[path] = record.perceptual_hash

        payload = {
            "version": 1,
            "algorithm": GALLERY_INDEX_ALGORITHM,
            "files": {
                path: {"perceptual_hash": phash}
                for path, phash in sorted(manifest.items())
            },
        }
        encoded = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
        ).encode("utf-8")
        uploaded, _ = self._git_put_file(
            GALLERY_INDEX_PATH,
            encoded,
            "Repair gallery perceptual index",
        )
        if uploaded and stale:
            logger.info(
                f"[Gallery] 已从远程感知索引清理 {len(stale)} 条不存在的图片路径。"
            )
        return (uploaded, manifest if uploaded else {})

    def _prepare_remote_upload_guard(
        self, category: str
    ) -> tuple[bool, tuple[IndexedImage, ...], int]:
        """Compatibility delegate; GallerySync owns remote upload admission snapshots."""
        return self.sync.prepare_remote_upload_guard(category)

    def _git_get_file(self, path: str) -> bytes | None:
        return self._remote_service().get_file(path)

    def _git_fetch_file_sha(self, path: str) -> str | None:
        return self._remote_service().fetch_file_sha(path)

    def _git_put_file(
        self, path: str, content: bytes, message: str, *, create_only: bool = False
    ) -> tuple[bool, str | None]:
        return self._remote_service().put_file(
            path, content, message, create_only=create_only
        )

    def _git_get_head_commit_and_tree(self) -> tuple[str, str] | None:
        return self._remote_service().get_head_commit_and_tree()

    def _git_create_github_blob(self, content: bytes) -> str | None:
        return self._remote_service().create_github_blob(content)

    def _git_verify_github_tree_exists(self, tree_sha: str) -> bool:
        return self._remote_service().verify_github_tree_exists(tree_sha)

    def _git_create_github_tree(
        self,
        base_tree_sha: str | None,
        entries: list[dict],
        *,
        context: str = "",
    ) -> str | None:
        return self._remote_service().create_github_tree(
            base_tree_sha, entries, context=context
        )

    def _git_create_github_tree_incrementally(
        self, entries: list[dict]
    ) -> str | None:
        return self._remote_service().create_github_tree_incrementally(entries)

    def _git_apply_category_tree_delta(
        self,
        category: str,
        base_tree_sha: str,
        deletes: tuple[dict[str, object], ...],
        upserts: tuple[dict[str, object], ...],
    ) -> str | None:
        return self._remote_service().apply_category_tree_delta(
            category, base_tree_sha, deletes, upserts
        )

    def _git_create_github_commit(
        self, message: str, tree_sha: str, parent_sha: str
    ) -> str | None:
        return self._remote_service().create_github_commit(
            message, tree_sha, parent_sha
        )

    def _git_update_github_ref(self, commit_sha: str) -> bool:
        return self._remote_service().update_github_ref(commit_sha)

    def _git_github_create_only_paths_exist(
        self, tree_sha: str, paths: set[str]
    ) -> bool | None:
        return self._remote_service().github_create_only_paths_exist(tree_sha, paths)

    def _git_commit_github_batch(
        self,
        items: list[tuple[str, bytes, str]],
        message: str,
        create_only_paths: set[str] | None = None,
    ) -> bool:
        """Compatibility delegate; GallerySync owns the GitHub batch transaction."""
        return self.sync.commit_github_batch(
            items,
            message,
            create_only_paths=create_only_paths,
        )

    def _git_push_batch_github(
        self,
        items: list[tuple[str, bytes]],
        *,
        create_only_paths: set[str] | None = None,
    ) -> bool:
        """Compatibility delegate; GallerySync owns GitHub content batching."""
        return self.sync.push_github_items(
            items, create_only_paths=create_only_paths
        )

    def _git_push_pending_items(self, items: list[tuple[str, bytes]]) -> tuple[int, int, int]:
        """Compatibility delegate; GallerySync owns pending push orchestration."""
        return self.sync.push_pending_items(items)

    def _git_delete_file(self, path: str, message: str) -> bool:
        """Compatibility delegate; GallerySync owns the delete transaction."""
        return self.sync.delete_file(path, message)

    def _to_git_path(self, local_abs_path: str) -> str | None:
        """将本地绝对路径转换为仓库中的相对路径。

        例如: .../gallery/ena/001.png → gallery/ena/001.png
        """
        try:
            rel = Path(local_abs_path).relative_to(self.gallery_root.parent)
            return rel.as_posix()
        except ValueError:
            return None

    @staticmethod
    def _format_gallery_path_difference(
        diff: GalleryPathDifference, limit: int = 5
    ) -> str:
        return _format_gallery_path_difference_impl(diff, limit=limit)


    @staticmethod
    def _format_sync_report(result: dict) -> str:
        return _format_sync_report_impl(result)


    def _git_sync_from_remote(self) -> dict[str, object]:
        """Compatibility delegate; GallerySync owns pull convergence."""
        return self.sync.sync_from_remote()

    def _git_push_file(self, local_abs_path: str) -> bool:
        """Compatibility delegate; GallerySync owns create-only single-file pushes."""
        return self.sync.push_file_create_only(local_abs_path)

    def _git_delete_remote_file(self, local_abs_path: str) -> bool:
        """删除本地路径对应的远程文件，并把结果反馈给一致性调用方。"""
        if not self._git_sync_enabled:
            return True
        git_path = self._to_git_path(local_abs_path)
        if not git_path:
            return False
        try:
            ok = self._git_delete_file(git_path, f"Delete {git_path}")
            if ok:
                logger.info(f"[Git Sync] 已从远程删除: {git_path}")
                return True
            return False
        except Exception as exc:
            logger.error(f"[Git Sync] 远程删除失败 {git_path}: {exc}")
            return False

    @staticmethod
    def _git_blob_sha(content: bytes) -> str:
        """计算 Git blob SHA，用于和远程 tree 中的 blob sha 快速对比。"""
        return git_blob_sha(content)

    def _git_push_all_local(self) -> tuple[int, int, int]:
        """Compatibility delegate; GallerySync owns push-all traversal."""
        return self.sync.push_all_local()

    def _git_startup_sync(self) -> None:
        """Compatibility delegate; GallerySync owns startup convergence."""
        return self.sync.startup_sync()

    def _start_sync_timer(self) -> None:
        """Compatibility delegate; GallerySync owns timer scheduling."""
        return self.sync.start_timer()

    def _sync_timer_cb(self) -> None:
        """Compatibility delegate; GallerySync owns periodic sync callbacks."""
        return self.sync.timer_callback()

    def _get_view_command_mode_text(self) -> str:
        return self.view_command_mode

    def _view_command_prefix(self) -> str:
        return "/" if self.view_command_mode == MODE_PREFIX else ""

    def _resolve_alias(self, name: str) -> str:
        return self.category_aliases.get(name, name)

    def _list_category_names(self) -> list[str]:
        return self.store.list_category_names()

    def _llm_gallery_hint(self) -> str:
        """Compact capability hint; never inject full catalog into every prompt."""
        return "可以通过 gallery_catalog 实时查询全部分类和别名。"

    @staticmethod
    def _normalize_match_text(text: str) -> str:
        return _normalize_gallery_match_text(text)

    def _resolve_gallery_category_query(self, query: str) -> str:
        return _resolve_gallery_category_query_impl(
            query,
            self._list_category_names(),
            self.category_aliases,
        )

    @staticmethod
    def _strip_at_prefix(text: str) -> str:
        return _strip_gallery_at_prefix(text)

    @staticmethod
    def _replace_command_aliases(text: str) -> str:
        return _replace_gallery_command_aliases(text, COMMAND_ALIASES)

    @staticmethod
    def _parse_aliases(entries: list) -> dict[str, str]:
        return _parse_gallery_aliases(entries)

    def _build_help_text(self, detailed: bool = False) -> str:
        prefix = self._view_command_prefix()
        if not detailed:
            return "\n".join(
                [
                    "Airi 画廊速查",
                    "",
                    "常用命令：",
                    "- /查看画廊：查看所有分类，先找到想看的角色或主题",
                    f"- {prefix}看看<分类>：随机发送一张；也可用 {prefix}查看<分类>",
                    f"- {prefix}看看<分类> N：随机发送 N 张；例如 {prefix}看分类3张，最多 {self.view_multiple_max} 张",
                    f"- {prefix}看全部<分类>：分类总览，也可用 {prefix}查看全部<分类>",
                    f"- {prefix}看看123 或 #123：直接查看指定编号；#123-125 连续查看",
                    f"- {prefix}看随机图片 N：仅从名字含「图片」的分类随机抽取，支持 {prefix}查看随机图片3张，默认 1 张，最多 {self.view_multiple_max} 张",
                     f"- /抽表情 N：从全图库随机抽取 N 张；不写数字默认 1 张，最多 {self.view_multiple_max} 张",
                    "- /看最近上传 N：查看最近上传的图片；不写数字默认 10 张",
                    "- /查看贡献：QQ 群或私聊查询自己累计贡献的图片数量",
                    "- /贡献榜：查看全图库贡献前 10 名和自己的排名",
                    "- /删除分类 分类名：仅 AstrBot 管理员可用，空分类直接删除，非空分类需要确认",
                    f"- /上传<分类>：先回复图片、多图或合并转发，再发送命令上传（快捷：/sz<分类>）",
                    "- 网页管理：AstrBot WebUI → 插件管理 → Airi Gallery → 图库管理，可选图并预览后移动分类",
                    "- /画廊帮助详细：查看完整命令说明",
                    "",
                    f"查看命令模式：{'前缀 /' if self.view_command_mode == MODE_PREFIX else '无前缀'}",
                ]
            )
        return "\n".join(
            [
                "Airi 画廊插件完整命令",
                "",
                "帮助：",
                "- /airi_gallery、/画廊帮助、/图库帮助：查看简洁版帮助",
                "- /画廊帮助详细：查看完整帮助",
                f"- /查看画廊、/分类列表：以图片卡片形式查看当前已创建的分类",
                f"- {prefix}看看<分类> / {prefix}查看<分类>：随机发送一张图片或表情包",
                f"- {prefix}看看<分类> N：随机发送 N 张，数量前空格可省略，支持 3张 或 3 张，最多 {self.view_multiple_max} 张",
                f"- {prefix}看随机图片 N：仅从名字含「图片」的分类随机抽取，支持 {prefix}查看随机图片3张，默认 1 张，最多 {self.view_multiple_max} 张",
                 f"- /抽表情：全图库随机抽取，支持 /抽表情3张，默认 1 张，最多 {self.view_multiple_max} 张",
                f"- {prefix}看全部<分类> / {prefix}查看全部<分类> / {prefix}查看所有<分类>：生成分类总览图",
                f"- {prefix}看看123 / {prefix}查看123 / #123：发送编号为 123 的图片；# 为独立数字快捷前缀",
                f"- {prefix}看100-110 / {prefix}看100 - 110 / #100-110：按编号范围查看，支持 至、到、～，最多 {VIEW_RANGE_MAX} 张",
                "- /看最近上传：默认 10 张，支持 /看最近、查看最近上传 5张",
                "- /昵称列表：以图片形式查看当前分类昵称映射",
                "",
                "内容管理：",
                "- /创建<分类>：创建一个新的分类文件夹",
                f"- /上传<分类>：回复图片、多图或合并转发聊天记录后上传到对应分类，单次最多 {UPLOAD_BATCH_MAX} 张（快捷：/sz<分类>）",
                "- /查看贡献：仅 QQ 群或私聊，查询自己的累计贡献图片数量",
                "- /贡献榜（/查看贡献榜、/贡献排行）：全图库累计贡献前 10 名和自己的排名",
                "- /删除123：删除编号为 123 的图片或表情包",
                "- /迁移图片 图片 airi图片 12,15-17：预览跨分类迁移（不改变编号，最多 50 张）",
                "- /确认迁移图片 N：5 分钟内按预览数量确认；/取消迁移图片：取消",
                "- /强制上传：仅在感知查重提示相似时确认仍然上传；完全重复不可绕过",
                "- /去重图库：扫描并删除本地图库中的重复图片，可追加分类名只清理单个分类",
                "- /删除分类 分类名：管理员专用；空分类直接删除，非空分类显示图片数量并等待确认",
                "- /确认删除分类 完整分类名：仅原发起管理员在同一会话中 5 分钟内可确认永久删除",
                "- /取消删除分类：撤销当前会话的待确认删除，不会删除图片",
                "",
                "WebUI 可视化分类移动（无需输入编号）：",
                "- AstrBot WebUI → 插件管理 → Airi Gallery → 图库管理；需要登录 WebUI",
                "- 单张：在图片上点「移动」，选择已有目标分类或输入新分类名",
                "- 批量：点「批量移动」，勾选或「选择本页」，同分类可跨页选择，最多 50 张",
                "- 点击「预览迁移」看缩略图（点图可放大），核对后再点「确认移动」；确认有效期 5 分钟",
                "- 图片内容和原编号保持不变；GitHub 同步需两端一致；Gitee 同步开启时暂不支持迁移",
                "",
                "维护与同步（建议管理员使用）：",
                "- /导入图库：重新扫描 gallery 并整理数字编号",
                "- /修复编号冲突：只修复重复编号，保留其他编号",
                "- /画廊检查：只读检查配置、权限、远程连接和插件更新",
                "- /立即同步：立即从远程仓库拉取新增图片到本地（别名：/同步远程）",
                "- /推送到远程：推送本地新增或变更图片，已存在则跳过",
                "- /推送本地删除：预览本地已删除、云端仍存在的图片，不会立即执行",
                "- /确认推送本地删除 N：5 分钟内按准确数量二次确认后删除远程图片",
                "- /取消推送：取消正在进行的批量推送",
                "",
                "说明：",
                f"- 当前浏览命令模式：{'前缀 /' if self.view_command_mode == MODE_PREFIX else '无前缀'}；#纯数字快捷方式始终可用",
                f"- 多图发送模式：{'普通消息（自动合并转发已关闭）' if self.view_forward_threshold == 51 else f'{self.view_forward_threshold} 张及以上合并转发'}",
                f"- 本地数据目录：data/plugin_data/{PLUGIN_NAME}/gallery",
                "- 子文件夹名就是分类名，文件名会自动保持为数字序号",
                f"- LLM 表情包工具：{'已启用' if self.llm_tool_enabled else '未启用'}",
                f"- 分类昵称数：{len(self.category_aliases)} 个",
            ]
        )

    async def _send_help_response(
        self, event: AstrMessageEvent, *, detailed: bool = False
    ) -> None:
        help_path = await self._build_help_image(detailed=detailed)
        if help_path:
            await event.send(event.image_result(str(help_path)))
        else:
            await event.send(event.plain_result(self._build_help_text(detailed=detailed)))
        cloud_text = self._build_cloud_gallery_help_text()
        if cloud_text:
            await event.send(event.plain_result(cloud_text))

    def _normalize_command_text(self, event: AstrMessageEvent, command: str) -> str:
        text = (event.message_str or "").strip()
        # 去掉回复/@bot 时自动附加的前缀
        text = self._strip_at_prefix(text) if text else ""
        if not text:
            return f"/{command}"
        if text.startswith("/"):
            return self._replace_command_aliases(text)

        command_pattern = rf"^(?:/)?{re.escape(command)}(?:\s+|$)(.*)$"
        match = re.match(command_pattern, text)
        if match:
            tail = match.group(1).strip()
            return f"/{command}" if not tail else f"/{command} {tail}"

        return f"/{command} {text}"

    def _get_event_actor_identity(self, event: AstrMessageEvent) -> tuple[str | None, str | None]:
        """尝试从 event 中解析出用户 id 及显示名，尽量兼容不同适配器。"""
        uid = None
        name = None
        # 常见直接属性
        for attr in ("user_id", "uid", "id"):
            val = getattr(event, attr, None)
            if val:
                uid = str(val)
                break

        # 发送者信息对象（可能存在 sender、user、author 等）
        sender = getattr(event, "sender", None) or getattr(event, "user", None) or getattr(event, "author", None)
        if sender:
            # 常见子属性
            for key in ("user_id", "id", "uid"):
                val = getattr(sender, key, None)
                if val:
                    uid = uid or str(val)
                    break
            # 名称
            for key in ("name", "nickname", "display_name", "username"):
                val = getattr(sender, key, None)
                if val:
                    name = str(val)
                    break

        # 退回到原始事件字典
        raw = getattr(event, "raw_event", None) or getattr(event, "raw", None)
        if isinstance(raw, dict):
            for key in ("user_id", "userId", "id"):
                if not uid and key in raw and raw[key]:
                    uid = str(raw[key])
                    break
            for key in ("name", "nickname", "username"):
                if not name and key in raw and raw[key]:
                    name = str(raw[key])
                    break

        return uid, name

    def _is_allowed(self, event: AstrMessageEvent) -> bool:
        """根据配置判断触发者是否有权限执行破坏性操作。"""
        if not self.use_permission:
            return True

        if read_bool_flag(event, "is_admin") or read_bool_flag(event, "is_master"):
            return True
        sender = getattr(event, "sender", None)
        if sender is not None and read_bool_flag(sender, "is_admin"):
            return True

        uid, name = self._get_event_actor_identity(event)
        if uid and uid in self.admins:
            return True
        if name and name in self.admins:
            return True
        if uid and uid in self.whitelist:
            return True
        if name and name in self.whitelist:
            return True

        return False

    def _match_view_command(self, normalized: str) -> re.Match[str] | None:
        return _match_gallery_view_command(
            normalized, use_prefix=self.view_command_mode == MODE_PREFIX
        )

    def _match_view_all_command(self, normalized: str) -> re.Match[str] | None:
        return _match_gallery_view_all_command(
            normalized, use_prefix=self.view_command_mode == MODE_PREFIX
        )

    def _parse_action(self, text: str) -> tuple[str, object] | None:
        normalized = text.strip()
        # 快捷命令替换：/sz → /上传，/看最近 → /看最近上传 等
        normalized = self._replace_command_aliases(normalized)
        # 浏览词语命令遵循前缀模式；纯数字 # 是独立的显式只读快捷前缀。
        # 管理类命令固定使用 '/' 前缀，避免和普通聊天文本冲突。
        if normalized == "/画廊帮助详细":
            return "help_detail", None
        if normalized in {"/airi_gallery", "/画廊帮助", "/图库帮助"}:
            return "help", None

        if normalized in {"/分类列表", "/查看画廊"}:
            return "list_categories", None

        # These have their own registered handlers; never interpret them as
        # a category named 贡献 or 画廊 after adding 查看 as a view alias.
        if normalized in {
            "查看画廊", "查看贡献", "/查看贡献",
            "贡献榜", "/贡献榜", "查看贡献榜", "/查看贡献榜",
            "贡献排行", "/贡献排行", "查看贡献排行", "/查看贡献排行",
        }:
            return None

        if normalized == "/导入图库":
            return "import", None
        if normalized == "/修复编号冲突":
            return "repair_duplicate_numbers", None

        if normalized == "/强制上传":
            return "force_similar_upload", None

        if normalized.startswith("/去重图库"):
            tail = normalized[len("/去重图库"):].strip()
            if tail:
                return "dedupe_gallery", _sanitize_component(self._resolve_alias(tail))
            return "dedupe_gallery", None

        dedupe_match = re.match(r"^/去重\s+(.+)$", normalized)
        if dedupe_match:
            target = dedupe_match.group(1).strip()
            if target:
                return "dedupe_gallery", _sanitize_component(self._resolve_alias(target))
            return "dedupe_gallery", None

        migration_preview = re.fullmatch(r"/迁移图片(?:\s+(.*))?", normalized)
        if migration_preview:
            return "preview_migration", (migration_preview.group(1) or "").strip()
        migration_confirm = re.fullmatch(r"/确认迁移图片(?:\s+(\d+))?", normalized)
        if migration_confirm:
            count = migration_confirm.group(1)
            return "confirm_migration", int(count) if count else None
        if normalized == "/取消迁移图片":
            return "cancel_migration", None

        if normalized == "/推送到远程":
            return "push_to_remote", None

        if normalized == "/推送本地删除":
            return "preview_local_deletes", None

        confirm_local_delete = re.fullmatch(r"/确认推送本地删除(?:\s+(\d+))?", normalized)
        if confirm_local_delete:
            count = confirm_local_delete.group(1)
            return "confirm_local_deletes", int(count) if count else None

        if normalized == "/取消推送本地删除":
            return "cancel_local_deletes", None

        if normalized in {"/立即同步", "/同步远程"}:
            return "sync_from_remote", None

        if normalized == "/取消推送":
            return "cancel_push", None

        draw_match = re.fullmatch(r"/抽表情(?:\s+(.+)|(\d+(?:\s*张)?))?", normalized)
        if draw_match:
            tail = (draw_match.group(1) or draw_match.group(2) or "").strip()
            if not tail:
                return "random_draw", 1
            count_match = re.fullmatch(r"(\d+)(?:\s*张)?", tail)
            if count_match:
                return "random_draw", int(count_match.group(1))
            return "random_draw_invalid", None

        create_match = re.match(r"^/创建\s*(.+)$", normalized)
        upload_match = re.match(r"^/上传\s*(.+)$", normalized)
        delete_action = _parse_gallery_delete_command(normalized)

        if create_match:
            target = create_match.group(1).strip()
            if not target:
                return None
            return "create_category", _sanitize_component(self._resolve_alias(target))

        if upload_match:
            parts = upload_match.group(1).strip().split()
            category = parts[0] if parts else DEFAULT_CATEGORY
            return "upload", _sanitize_component(self._resolve_alias(category))

        if delete_action is not None:
            return delete_action

        # Recent uploads retain their existing optional / prefix and accept 查看,
        # compact counts and the optional 张 suffix.
        recent_match = re.fullmatch(
            r"/?(?:查看|看)最近(?:上传)?(?:\s*(\d+)(?:\s*张)?)?", normalized
        )
        if recent_match:
            count = int(recent_match.group(1)) if recent_match.group(1) else 10
            count = max(1, min(count, 50))
            return "view_recent", count

        # Fixed phrases take precedence over category views.
        random_image_match = re.fullmatch(
            r"/(?:查看|看)随机图片(?:\s+(.*)|(\d+(?:\s*张)?))?"
            if getattr(self, "view_command_mode", "no_prefix") == "prefix"
            else r"/?(?:查看|看)随机图片(?:\s+(.*)|(\d+(?:\s*张)?))?",
            normalized,
        )
        if random_image_match:
            tail = (random_image_match.group(1) or random_image_match.group(2) or "").strip()
            if not tail:
                return "random_category_images", 1
            count_match = re.fullmatch(r"(\d+)(?:\s*张)?", tail)
            if count_match:
                return "random_category_images", int(count_match.group(1))
            # Preserve legacy feedback, but don't turn bare 查看随机图片 followed
            # by arbitrary prose into an error message.
            if normalized.startswith("/") or normalized.startswith("看随机图片"):
                return "random_category_images_invalid", None
            return None

        view_all_match = self._match_view_all_command(normalized)
        if view_all_match:
            target = view_all_match.group(1).strip()
            if not target or not _should_handle_gallery_category_view(
                normalized, target, self._list_category_names(), self.category_aliases
            ):
                return None
            return "view_all_category", _sanitize_component(self._resolve_alias(target))

        view_match = self._match_view_command(normalized)
        if view_match:
            target = view_match.group(1).strip()
            if not target:
                return None
            target_kind, target_value = _parse_gallery_view_target(target)
            if target_kind == "range":
                return "view_range", target_value
            if target_kind == "number":
                return "view_number", target_value
            categories = self._list_category_names()
            if target_kind == "category":
                target_kind, target_value = _parse_gallery_view_target(
                    target, categories=categories, category_aliases=self.category_aliases
                )
            if target_kind == "multiple":
                cat, num = target_value
                if not _should_handle_gallery_category_view(
                    normalized, cat, categories, self.category_aliases
                ):
                    return None
                return "view_multiple", (_sanitize_component(self._resolve_alias(cat)), num)
            if not _should_handle_gallery_category_view(
                normalized, str(target_value), categories, self.category_aliases
            ):
                return None
            return "view_category", _sanitize_component(self._resolve_alias(target_value))

        return None

    @property
    def _hash_index_path(self) -> Path:
        store = self.__dict__.get("store")
        if store is not None:
            return store.hash_index_path
        return self.__dict__.get("_compat_hash_index_path", Path("hash_index.json"))

    @_hash_index_path.setter
    def _hash_index_path(self, value: Path) -> None:
        store = self.__dict__.get("store")
        if store is not None:
            store.hash_index_path = Path(value)
        else:
            self.__dict__["_compat_hash_index_path"] = Path(value)

    @property
    def _hash_index(self) -> dict[str, dict]:
        store = self.__dict__.get("store")
        if store is not None:
            return store.hash_index
        return self.__dict__.setdefault("_compat_hash_index", {})

    @_hash_index.setter
    def _hash_index(self, value: dict[str, dict]) -> None:
        store = self.__dict__.get("store")
        if store is not None:
            store.hash_index = value
        else:
            self.__dict__["_compat_hash_index"] = value

    @property
    def _hash_index_dirty(self) -> bool:
        store = self.__dict__.get("store")
        if store is not None:
            return store.hash_index_dirty
        return bool(self.__dict__.get("_compat_hash_index_dirty", False))

    @_hash_index_dirty.setter
    def _hash_index_dirty(self, value: bool) -> None:
        store = self.__dict__.get("store")
        if store is not None:
            store.hash_index_dirty = bool(value)
        else:
            self.__dict__["_compat_hash_index_dirty"] = bool(value)

    @property
    def _hash_index_lock(self):
        store = self.__dict__.get("store")
        if store is not None:
            return store.hash_index_lock
        lock = self.__dict__.get("_compat_hash_index_lock")
        if lock is None:
            lock = threading.RLock()
            self.__dict__["_compat_hash_index_lock"] = lock
        return lock

    @property
    def _category_hash_cache(self) -> dict[str, set[str]]:
        store = self.__dict__.get("store")
        if store is not None:
            return store.category_hash_cache
        return self.__dict__.setdefault("_compat_category_hash_cache", {})

    @_category_hash_cache.setter
    def _category_hash_cache(self, value: dict[str, set[str]]) -> None:
        store = self.__dict__.get("store")
        if store is not None:
            store.category_hash_cache = value
        else:
            self.__dict__["_compat_category_hash_cache"] = value

    def _category_dir(self, category: str) -> Path:
        return self.store.category_dir(category)

    def _resolve_existing_category_dir(self, category: str) -> Path | None:
        return self.store.resolve_existing_category_dir(category)

    def _iter_image_files(self) -> list[Path]:
        return self.store.iter_image_files()

    def _next_index(self) -> int:
        return self.store.next_index()

    def _find_by_index(self, index: int) -> Path | None:
        return self.store.find_by_index(index)

    def _iter_category_images(self, category: str) -> list[Path]:
        return self.store.iter_category_images(category)

    @staticmethod
    def _bytes_hash(content: bytes) -> str:
        return GalleryStore.bytes_hash(content)

    def _file_hash(self, path: Path) -> str | None:
        return self.store.file_hash(path)

    def _load_hash_index(self) -> None:
        self.store.load_hash_index()

    def _save_hash_index(self, force: bool = False) -> None:
        self.store.save_hash_index(force=force)

    def _hash_index_key(self, path: Path) -> str | None:
        return self.store.hash_index_key(path)

    @staticmethod
    def _hash_index_stat(path: Path) -> dict[str, int]:
        return GalleryStore.hash_index_stat(path)

    def _remember_file_hash(
        self,
        path: Path,
        digest: str,
        category: str | None = None,
        save: bool = True,
        perceptual_hash: str | None = None,
    ) -> None:
        self.store.remember_file_hash(
            path,
            digest,
            category=category,
            save=save,
            perceptual_hash=perceptual_hash,
        )

    def _remember_verified_remote_content(
        self,
        git_path: str,
        content: bytes,
        remote_sha: str,
        save: bool = True,
    ) -> None:
        self.store.remember_verified_remote_content(
            git_path, content, remote_sha, save=save
        )

    def _forget_file_hash(self, path_or_key: Path | str, save: bool = True) -> None:
        self.store.forget_file_hash(path_or_key, save=save)

    def _file_hash_cached(
        self, path: Path, category: str | None = None, save: bool = True
    ) -> str | None:
        return self.store.file_hash_cached(path, category=category, save=save)

    def _category_hashes(self, category: str, save: bool = True) -> set[str]:
        return self.store.category_hashes(category, save=save)

    def _invalidate_category_hash_cache(self, category: str) -> None:
        self.store.invalidate_category_hash_cache(category)

    def _store_unique_image_batch(
        self,
        category_dir: Path,
        category: str,
        candidates: list[tuple[str, bytes]],
        *,
        remote_records: tuple[IndexedImage, ...] = (),
        remote_checked: bool = True,
        min_index: int = 1,
        stop_on_similar: bool = False,
    ) -> list[tuple[Path | None, IndexedUploadDecision]]:
        """Compatibility delegate; GalleryStore owns batch admission/storage."""
        return self.store.store_unique_image_batch(
            category_dir,
            category,
            candidates,
            remote_records=remote_records,
            remote_checked=remote_checked,
            min_index=min_index,
            stop_on_similar=stop_on_similar,
        )

    def _store_unique_image(
        self,
        category_dir: Path,
        category: str,
        ext: str,
        image_bytes: bytes,
        *,
        remote_records: tuple[IndexedImage, ...] = (),
        remote_checked: bool = True,
        min_index: int = 1,
        force_similar: bool = False,
        fingerprint: ImageFingerprint | None = None,
    ) -> tuple[Path | None, IndexedUploadDecision]:
        """Compatibility delegate; GalleryStore owns single-image admission/storage."""
        return self.store.store_unique_image(
            category_dir,
            category,
            ext,
            image_bytes,
            remote_records=remote_records,
            remote_checked=remote_checked,
            min_index=min_index,
            force_similar=force_similar,
            fingerprint=fingerprint,
        )

    def _rollback_stored_image(self, path: Path, category: str) -> None:
        """Compatibility delegate; GalleryStore owns staged local rollback."""
        return self.store.rollback_stored_image(path, category)

    def _rollback_staged_uploads(
        self, staged_paths: list[Path], category: str
    ) -> None:
        """回滚同一逻辑上传事务中已经写入本地的全部候选。"""
        for path in reversed(staged_paths):
            self._rollback_stored_image(path, category)

    def _push_staged_upload_transaction(
        self, staged_paths: list[Path], category: str
    ) -> bool:
        """Compatibility delegate; GallerySync owns the staged upload transaction."""
        return self.sync.push_staged_upload_transaction(staged_paths, category)

    async def _delete_image_consistently(self, image_path: Path, category: str) -> bool:
        """远端启用时先删远端；提交本地删除前重新确认仍是原文件。"""
        from contextlib import nullcontext
        import hashlib

        local_write_lock = getattr(self, "_gallery_write_lock", None)
        local_guard = local_write_lock if local_write_lock is not None else nullcontext()
        expected_digest: bytes | None = None
        was_missing = False

        if self._git_sync_enabled:
            # 网络请求前在本地写锁内固定“我要删除的这一份内容”。
            # 随后释放锁，避免 Git API 延迟阻塞上传/其他本地写操作。
            with local_guard:
                try:
                    expected_digest = hashlib.sha256(image_path.read_bytes()).digest()
                except FileNotFoundError:
                    was_missing = True
                except OSError as exc:
                    logger.warning(f"[Gallery] 删除前读取本地文件失败 {image_path}: {exc}")
                    return False

            remote_ok = await asyncio.to_thread(
                self._git_delete_remote_file, str(image_path)
            )
            if not remote_ok:
                logger.warning(
                    f"[Gallery] 远端删除失败，本地文件已保留: {image_path}"
                )
                return False

        # 远端请求期间不持有本地锁；真正 unlink 前重新获取锁并校验内容，
        # 防止同路径被同步/上传/人工操作替换后误删新文件。
        with local_guard:
            if self._git_sync_enabled:
                try:
                    current_digest = hashlib.sha256(image_path.read_bytes()).digest()
                except FileNotFoundError:
                    return True
                except OSError as exc:
                    logger.warning(f"[Gallery] 删除前复核本地文件失败 {image_path}: {exc}")
                    return False

                if was_missing or current_digest != expected_digest:
                    logger.warning(
                        f"[Gallery] 本地文件已在远端删除期间发生变化，为避免误删已保留: {image_path}"
                    )
                    return False

            try:
                image_path.unlink()
            except FileNotFoundError:
                return True
            except OSError as exc:
                logger.warning(f"[Gallery] 本地删除失败 {image_path}: {exc}")
                return False

            self._invalidate_category_hash_cache(category)
            self._forget_file_hash(image_path)
            return True

    async def _dedupe_gallery(self, category: str | None = None) -> tuple[int, list[str]]:
        """删除重复内容，保留每个分类中首次出现的图片。"""
        if category:
            categories = [_sanitize_component(category)]
        else:
            categories = [
                path.name
                for path in self.gallery_root.iterdir()
                if path.is_dir() and path.name != "generated"
            ] if self.gallery_root.exists() else []

        removed = 0
        deleted_examples: list[str] = []
        for cat in categories:
            seen_hashes: set[str] = set()
            for image_path in self._iter_category_images(cat):
                digest = self._file_hash_cached(image_path, category=cat, save=False)
                if not digest:
                    continue
                if digest in seen_hashes:
                    rel = image_path.relative_to(self.gallery_root).as_posix()
                    git_path = self._to_git_path(str(image_path))
                    if await self._delete_image_consistently(image_path, cat):
                        if git_path:
                            self._sha_cache.pop(git_path, None)
                        removed += 1
                        if len(deleted_examples) < 5:
                            deleted_examples.append(rel)
                    continue
                seen_hashes.add(digest)
            self._save_hash_index()
        return removed, deleted_examples

    def _prepare_generated_output_dir(self) -> Path:
        output_dir = self.plugin_data_dir / "generated"
        removed = cleanup_generated_files(output_dir)
        if removed:
            logger.info(f"[Gallery] 已清理 {removed} 个过期/超额生成图片缓存。")
        return output_dir

    def _iter_recent_images(self, count: int = 10) -> list[Path]:
        """按文件修改时间倒序返回最近上传的 N 张图片（排除 generated 目录）。"""
        generated_dir = self.plugin_data_dir / "generated"
        all_images = [
            path for path in self.gallery_root.rglob("*")
            if _is_image_file(path) and not path.is_relative_to(generated_dir)
        ]
        all_images.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return all_images[:count]

    def _count_category_images(self, category: str) -> int:
        return len(self._iter_category_images(category))

    def _extract_image_components(self, components: list[object]) -> list[Image]:
        images: list[Image] = []
        for component in components:
            if isinstance(component, Image):
                images.append(component)
            elif isinstance(component, Reply) and component.chain:
                images.extend(self._extract_image_components(list(component.chain)))
        return images

    async def _materialize_quoted_image_ref(
        self, event: AstrMessageEvent, image_ref: str
    ) -> tuple[Path, bytes] | None:
        """把引用图片候选落到本地；裸 OneBot 文件标识失败时尝试 get_image。"""
        image_ref = str(image_ref or "").strip()
        if not image_ref:
            return None

        async def materialize(ref: str) -> tuple[Path, bytes] | None:
            try:
                image_component = Image(file=ref)
                image_path = Path(await image_component.convert_to_file_path())
                if image_path.exists() and image_path.is_file():
                    return image_path, image_path.read_bytes()
            except Exception:
                return None
            return None

        direct = await materialize(image_ref)
        if direct:
            return direct
        if OneBotClient is None:
            return None

        try:
            client = OneBotClient(event)
            params_list = (
                {"file": image_ref},
                {"file_id": image_ref},
                {"id": image_ref},
                {"image": image_ref},
            )
            for params in params_list:
                data = await client.call(
                    "get_image",
                    params,
                    warn_on_all_failed=False,
                    unwrap_data=True,
                )
                if not isinstance(data, dict):
                    continue
                for key in ("url", "file", "path"):
                    resolved_ref = data.get(key)
                    if not isinstance(resolved_ref, str):
                        continue
                    resolved_ref = resolved_ref.strip()
                    if not resolved_ref or resolved_ref == image_ref:
                        continue
                    resolved = await materialize(resolved_ref)
                    if resolved:
                        return resolved
        except Exception as exc:
            logger.debug(f"OneBot 引用图片恢复失败: {image_ref[:128]}: {exc}")
        return None

    async def _get_reply_onebot_image_refs(self, event: AstrMessageEvent) -> list[str]:
        """从 Reply ID 对应的 OneBot 原消息保留 QQ 表情的 url/file 多候选。"""
        if OneBotClient is None:
            return []
        reply_component = next(
            (component for component in event.get_messages() if isinstance(component, Reply)),
            None,
        )
        if reply_component is None:
            return []
        reply_id = getattr(reply_component, "id", None)
        if reply_id is None or not str(reply_id).strip():
            return []
        try:
            payload = await OneBotClient(event).get_msg(reply_id)
        except Exception as exc:
            logger.debug(f"读取 OneBot 引用原消息失败: {exc}")
            return []
        return extract_onebot_quoted_image_refs(payload)

    async def _get_reply_images(self, event: AstrMessageEvent) -> list[tuple[Path, bytes]]:
        """提取回复消息中的所有图片，支持多图、转发及 QQ 下载/商城表情。"""
        results: list[tuple[Path, bytes]] = []
        components = list(event.get_messages())
        for image_component in self._extract_image_components(components):
            try:
                image_path = Path(await image_component.convert_to_file_path())
                if image_path.exists():
                    results.append((image_path, image_path.read_bytes()))
            except Exception as exc:
                logger.warning(f"读取引用图片失败: {exc}")

        try:
            from astrbot.core.utils.quoted_message import extract_quoted_message_images
        except Exception:
            extract_quoted_message_images = None

        if extract_quoted_message_images:
            try:
                image_refs = await extract_quoted_message_images(event)
            except Exception as exc:
                logger.warning(f"解析合并转发图片失败: {exc}")
                image_refs = []

            seen_refs: set[str] = set()
            for image_ref in image_refs:
                if not isinstance(image_ref, str):
                    continue
                image_ref = image_ref.strip()
                if not image_ref or image_ref in seen_refs:
                    continue
                seen_refs.add(image_ref)
                materialized = await self._materialize_quoted_image_ref(event, image_ref)
                if materialized:
                    results.append(materialized)

        # AstrBot 的通用 quoted parser 会把 OneBot image 的 url/file 折叠成一个引用。
        # QQ 下载/商城表情的 CDN URL 若在当前环境不可达，需要回到原消息保留 file
        # 候选，并通过 NapCat get_image 恢复；正常引用已经成功时不触发此额外请求。
        if not results:
            seen_refs: set[str] = set()
            for image_ref in await self._get_reply_onebot_image_refs(event):
                if image_ref in seen_refs:
                    continue
                seen_refs.add(image_ref)
                materialized = await self._materialize_quoted_image_ref(event, image_ref)
                if materialized:
                    results.append(materialized)

        unique = deduplicate_upload_candidates_by_content(
            results, collapse_quoted_renderings=True
        )
        if len(unique) < len(results):
            logger.info(
                f"[Gallery] 引用消息提取到 {len(results)} 份图片数据，"
                f"已合并为 {len(unique)} 张实际图片。"
            )
        return unique

    async def _handle_view_number(self, event: AstrMessageEvent, index: int):
        image_path = self._find_by_index(index)
        if not image_path:
            await event.send(event.plain_result(f"未找到编号为 {index} 的图片或表情包。"))
            return
        await event.send(event.image_result(str(image_path)))

    async def _handle_view_range(self, event: AstrMessageEvent, start: int, end: int):
        if start > end:
            start, end = end, start

        total = end - start + 1
        if total > VIEW_RANGE_MAX:
            await event.send(event.plain_result(f"最多一次按范围查看 {VIEW_RANGE_MAX} 张图片哦。"))
            return

        indexed_paths: dict[int, Path] = {}
        for path in self._iter_image_files():
            if not path.stem.isdigit():
                continue
            index = int(path.stem)
            if start <= index <= end and index not in indexed_paths:
                indexed_paths[index] = path

        paths = [indexed_paths[index] for index in range(start, end + 1) if index in indexed_paths]
        if not paths:
            await event.send(event.plain_result(f"未找到编号范围 {start}-{end} 内的图片或表情包。"))
            return

        if len(paths) >= self.view_forward_threshold:
            await self._send_as_forward(event, paths)
        else:
            await self._send_as_single(event, paths)

        missing = [index for index in range(start, end + 1) if index not in indexed_paths]
        if missing:
            preview = "、".join(str(index) for index in missing[:20])
            suffix = f" 等 {len(missing)} 个" if len(missing) > 20 else ""
            await event.send(event.plain_result(f"已发送 {len(paths)} 张；未找到编号：{preview}{suffix}。"))

    async def _notify_unavailable_view_category(self, event: AstrMessageEvent, category: str):
        """Explain missing or empty categories without silently dropping view commands."""
        if self._resolve_existing_category_dir(category) is None:
            message = (
                f"画廊中不存在分类「{category}」。"
                "请发送 /查看画廊 查看当前所有分类；"
                f"或者使用命令 /创建 {category} 创建该分类。"
            )
        else:
            message = f"分类「{category}」目前没有图片，可以发送 /查看画廊 查看其他分类。"
        await event.send(event.plain_result(message))

    def _view_hint_scope(self, event: AstrMessageEvent) -> tuple[str, str] | None:
        """Require a stable sender and session; never group unidentified users."""
        try:
            sender = str(event.get_sender_id() or "").strip()
            session = event_session_key(event)
            if sender and session and not session.startswith("event:"):
                return session, sender
        except Exception:
            pass
        return None

    def _reset_view_hint_streak(self, event: AstrMessageEvent) -> None:
        if not getattr(self, "view_hint_enabled", False):
            return
        scope = self._view_hint_scope(event)
        if scope is not None:
            self._view_hint_tracker.reset(scope)

    async def _maybe_send_view_hint(
        self, event: AstrMessageEvent, category: str, image_count: int
    ) -> None:
        """Teach batch viewing without impacting the original image response."""
        if not getattr(self, "view_hint_enabled", False):
            return
        try:
            scope = self._view_hint_scope(event)
            if scope is None:
                return
            limit = min(self.view_multiple_max, image_count)
            if limit < 2:
                self._view_hint_tracker.reset(scope)
                return
            raw_id = getattr(getattr(event, "message_obj", None), "message_id", None)
            message_id = str(raw_id).strip() if raw_id is not None else None
            if message_id in ("", "0", "None"):
                message_id = None
            if not self._view_hint_tracker.record(scope, category, message_id):
                return

            count = min(5, limit)
            # Reuse the actual alias and prefix the user already knows. Validate
            # the suggested command with the same parser before advertising it.
            original = self._event_gallery_command_text(event).strip()
            command = f"{original} {count}"
            expected = ("view_multiple", (category, count))
            parsed = self._parse_action(command)
            if parsed != expected:
                command = f"{self._view_command_prefix()}看{category} {count}"
                parsed = self._parse_action(command)
            if parsed == expected:
                message = (
                    f"小提示～发送「{command}」就可以一次随机看 {count} 张图片哦！"
                    f"数量可以自行调整，这个分类最多一次看 {limit} 张。"
                    "更多用法请发送 /画廊帮助。"
                )
            else:
                message = "小提示～画廊支持一次查看多张图片，更多用法请发送 /画廊帮助。"
            await event.send(event.plain_result(message))
        except Exception as exc:
            # Optional advice must not make an already successful browse fail.
            logger.debug(f"[画廊提示] 跳过提示：{type(exc).__name__}")

    async def _send_random_view(
        self, event: AstrMessageEvent, images: list[Path], count: int, *,
        direct_single: bool = True,
    ) -> list[Path]:
        """Reserve unseen images before awaiting transport; commit only sent paths."""
        scope = self._view_hint_scope(event) if self.view_repeat_avoidance_enabled else None
        reservation = self._recent_random_views.reserve(scope, images, count)
        picks = reservation.paths
        sent: list[Path] = []
        try:
            if not picks:
                return sent
            if direct_single and len(picks) == 1:
                await event.send(event.image_result(str(picks[0])))
                sent = picks
            elif len(picks) >= self.view_forward_threshold:
                sent = await self._send_as_forward(event, picks)
            else:
                sent = await self._send_as_single(event, picks)
            return sent
        finally:
            self._recent_random_views.finish(reservation, sent)

    async def _handle_view_category(self, event: AstrMessageEvent, category: str):
        images = self._iter_category_images(category)
        if not images:
            await self._notify_unavailable_view_category(event, category)
            return
        if await self._send_random_view(event, images, 1):
            await self._maybe_send_view_hint(event, category, len(images))

    async def _handle_view_all_category(self, event: AstrMessageEvent, category: str):
        images = self._iter_category_images(category)
        if not images:
            await self._notify_unavailable_view_category(event, category)
            return

        collage_path = await self._build_category_collage(category, images)
        if not collage_path:
            return

        await event.send(event.image_result(str(collage_path)))

    async def _handle_view_multiple(self, event: AstrMessageEvent, category: str, count: int):
        images = self._iter_category_images(category)
        if not images:
            await self._notify_unavailable_view_category(event, category)
            return

        if count > self.view_multiple_max:
            await event.send(event.plain_result(f"最多一次查看 {self.view_multiple_max} 张图片哦。"))
            return

        count = max(1, min(self.view_multiple_max, int(count)))
        await self._send_random_view(event, images, count, direct_single=False)
        if count > 1:
            self._reset_view_hint_streak(event)

    async def _handle_random_category_images(self, event: AstrMessageEvent, count: int):
        """从分类名含「图片」的所有图片中均匀随机抽取，不重复。"""
        if count > self.view_multiple_max:
            await event.send(event.plain_result(f"最多一次查看 {self.view_multiple_max} 张图片哦。"))
            return

        categories = [name for name in self._list_category_names() if "图片" in name]
        if not categories:
            await event.send(event.plain_result("画廊中没有名称包含「图片」的分类。"))
            return

        images = [
            path
            for category in categories
            for path in self._iter_category_images(category)
        ]
        if not images:
            await event.send(event.plain_result("名称包含「图片」的分类目前没有图片。"))
            return

        count = max(1, min(self.view_multiple_max, int(count)))
        await self._send_random_view(event, images, count)

    async def _handle_random_draw(self, event: AstrMessageEvent, count: int):
        """从全图库随机抽取 N 张图片或表情包。"""
        if count > self.view_multiple_max:
            await event.send(event.plain_result(f"最多一次抽取 {self.view_multiple_max} 张图片哦。"))
            return

        count = max(1, min(self.view_multiple_max, int(count)))
        images = self._iter_image_files()
        if not images:
            await event.send(event.plain_result("图库中还没有任何图片。"))
            return

        await self._send_random_view(event, images, count)

    async def _handle_view_recent(self, event: AstrMessageEvent, count: int):
        """发送最近上传的 N 张图片。"""
        images = self._iter_recent_images(count)
        if not images:
            await event.send(event.plain_result("图库中还没有任何图片。"))
            return

        if len(images) >= self.view_forward_threshold:
            await self._send_as_forward(event, images)
        else:
            for path in images:
                try:
                    await event.send(event.image_result(str(path)))
                except Exception as exc:
                    logger.warning(f"发送图片失败 {path}: {exc}")

    async def _send_as_forward(self, event: AstrMessageEvent, paths: list[Path]) -> list[Path]:
        try:
            from astrbot.api.message_components import Node, Nodes
        except ImportError:
            return await self._send_as_single(event, paths)

        try:
            bot_id = getattr(event.message_obj, "self_id", None) or "0"
            nodes = [
                Node(
                    uin=str(bot_id),
                    name="Airi 画廊",
                    content=[Image.fromFileSystem(str(path))],
                )
                for path in paths
            ]
            await event.send(event.chain_result([Nodes(nodes)]))
            return paths
        except Exception as exc:
            logger.warning(f"合并转发多图失败，回退到单条消息模式：{exc}")
            return await self._send_as_single(event, paths)

    async def _send_as_single(self, event: AstrMessageEvent, paths: list[Path]) -> list[Path]:
        try:
            result = event.make_result()
            for path in paths:
                result.file_image(str(path))
            await event.send(result)
            return paths
        except Exception as exc:
            logger.warning(f"一次性发送多图失败：{exc}")
            sent: list[Path] = []
            for path in paths:
                try:
                    await event.send(event.image_result(str(path)))
                    sent.append(path)
                except Exception as exc2:
                    logger.warning(f"发送图片失败 {path}: {exc2}")
            return sent

    async def _handle_create_category(self, event: AstrMessageEvent, category: str):
        category_dir = self._category_dir(category)
        if category_dir.exists():
            await event.send(event.plain_result(f"分类【{category}】已存在。"))
            return

        category_dir.mkdir(parents=True, exist_ok=True)
        await event.send(event.plain_result(f"已创建分类【{category}】。"))

    async def _handle_list_categories(self, event: AstrMessageEvent):
        if not self.gallery_root.exists():
            await event.send(event.plain_result("当前没有任何分类。"))
            return

        categories = sorted(
            [
                path.name
                for path in self.gallery_root.iterdir()
                if path.is_dir() and path.name != "generated"
            ],
            key=lambda name: name.lower(),
        )

        if not categories:
            await event.send(event.plain_result("当前没有任何分类。"))
            return

        card_path = await self._build_category_list_image(categories)
        if card_path:
            await event.send(event.image_result(str(card_path)))
            return

        await event.send(
            event.plain_result(
                f"当前分类共 {len(categories)} 个：\n" + "\n".join(categories)
            )
        )

    @staticmethod
    def _upload_match_label(match: UploadMatch) -> str:
        return _format_upload_match_label_impl(match)

    def _load_upload_match_preview_bytes_sync(
        self, match: UploadMatch
    ) -> bytes | None:
        local_path = resolve_gallery_local_path(self.gallery_root.parent, match.path)
        if local_path is not None and local_path.exists():
            try:
                return local_path.read_bytes()
            except OSError as exc:
                logger.warning(f"读取本地查重候选失败 {match.path}: {exc}")

        if not self._git_sync_enabled:
            return None
        try:
            return self._git_get_file(match.path)
        except Exception as exc:
            logger.warning(f"读取远程查重候选失败 {match.path}: {exc}")
            return None

    @staticmethod
    def _format_upload_preview_size(size: int) -> str:
        if size >= 1024 * 1024:
            return f"{size / (1024 * 1024):.1f} MiB"
        if size >= 1024:
            return f"{size / 1024:.1f} KiB"
        return f"{size} B"

    async def _send_upload_decision_hint(
        self,
        event: AstrMessageEvent,
        decision: IndexedUploadDecision,
        *,
        pending_image_bytes: bytes,
        pending_name: str | None = None,
    ) -> None:
        matches: list[UploadMatch] = []
        is_exact = decision.exact_match is not None
        if is_exact:
            matches = [decision.exact_match]
            label = self._upload_match_label(decision.exact_match).split("（", 1)[0]
            await event.send(
                event.plain_result(
                    f"发现完全重复图片：{label}。已禁止重复上传。\n"
                    "下面是图库候选与待上传图片的对比："
                )
            )
        elif decision.similar_matches:
            matches = list(decision.similar_matches)
            labels = "、".join(self._upload_match_label(match) for match in matches)
            await event.send(
                event.plain_result(
                    f"发现相似图片：{labels}\n"
                    "下面按相似度从高到低展示图库候选与待上传图片的对比。\n"
                    "如果确认它们不是同一张图，可在 5 分钟内发送 /强制上传。"
                )
            )

        if not matches:
            return

        output_dir = self._prepare_generated_output_dir()
        pending_label = str(pending_name or "").strip() or "待上传图片"
        pending_detail = (
            f"{pending_label} · "
            f"{self._format_upload_preview_size(len(pending_image_bytes))}"
        )

        for index, match in enumerate(matches, start=1):
            candidate_bytes = await asyncio.to_thread(
                self._load_upload_match_preview_bytes_sync, match
            )
            match_path = Path(match.path)
            category = match_path.parent.name or "未知分类"
            filename = match_path.name or match.path
            number_text = f"#{match.number}" if match.number is not None else "#?"
            if is_exact:
                relation = "完全重复"
            else:
                relation = f"相似度 {max(0.0, min(1.0, float(match.similarity))) * 100:.1f}%"
            candidate_detail = (
                f"{number_text} · {category} · {filename} · {relation}"
            )
            output_path = output_dir / (
                f"qq_upload_compare_{time.time_ns()}_{index}.png"
            )
            try:
                await asyncio.to_thread(
                    _build_upload_comparison_card,
                    candidate_bytes,
                    pending_image_bytes,
                    output_path,
                    candidate_title="库内图片",
                    candidate_detail=candidate_detail,
                    pending_title="待上传图片",
                    pending_detail=pending_detail,
                    font_path=self.collage_font_path,
                )
                await event.send(event.image_result(str(output_path)))
            except Exception as exc:
                logger.warning(f"生成 QQ 查重对比图失败 {match.path}: {exc}")
                local_path = resolve_gallery_local_path(
                    self.gallery_root.parent, match.path
                )
                if local_path is not None and local_path.exists():
                    try:
                        await event.send(event.image_result(str(local_path)))
                    except Exception as send_exc:
                        logger.warning(
                            f"发送查重候选回退图失败 {match.path}: {send_exc}"
                        )

    async def _send_batch_upload_comparisons(
        self, event: AstrMessageEvent, conflicts: list[tuple]
    ) -> None:
        """Send at most one detail message; never fall back to individual sends."""
        if not conflicts:
            return
        try:
            from astrbot.api.message_components import Plain, Node, Nodes
            bot_id = str(getattr(event.message_obj, "self_id", None) or "0")
            output_dir = self._prepare_generated_output_dir()
            entries = []
            for position, match, is_exact, image_bytes in conflicts[:UPLOAD_BATCH_COMPARE_MAX]:
                relation = "完全重复" if is_exact else "相似图片"
                label = f"第 {position} 张 · {relation} · {self._upload_match_label(match)}"
                content = [Plain(label)]
                try:
                    # Exact matches have the same content, so no remote preview fetch is needed.
                    candidate_bytes = image_bytes if is_exact else await asyncio.to_thread(
                        self._load_upload_match_preview_bytes_sync, match
                    )
                    output_path = output_dir / f"qq_upload_compare_{time.time_ns()}_{position}.png"
                    await asyncio.to_thread(
                        _build_upload_comparison_card,
                        candidate_bytes,
                        image_bytes,
                        output_path,
                        candidate_title="库内图片",
                        candidate_detail=self._upload_match_label(match),
                        pending_title="待上传图片",
                        pending_detail=f"提取顺序第 {position} 张",
                        font_path=self.collage_font_path,
                    )
                    content.append(Image.fromFileSystem(str(output_path)))
                except Exception as exc:
                    logger.warning("[Gallery] 批量查重对比图生成失败：%s", type(exc).__name__)
                    content.append(Plain("（对比图生成失败）"))
                entries.append(content)
            if len(conflicts) > UPLOAD_BATCH_COMPARE_MAX:
                remaining = [
                    f"第 {position} 张：{self._upload_match_label(match)}"
                    for position, match, _, _ in conflicts[UPLOAD_BATCH_COMPARE_MAX:]
                ]
                entries.append([Plain(
                    f"其余 {len(remaining)} 张仅列出匹配信息，以限制转发大小：\n"
                    + "；".join(remaining)
                )])
            if len(conflicts) <= 2:
                chain = []
                for content in entries:
                    chain.extend(content)
                await event.send(event.chain_result(chain))
            else:
                nodes = [
                    Node(uin=bot_id, name="Airi 画廊", content=content)
                    for content in entries
                ]
                await event.send(event.chain_result([Nodes(nodes)]))
        except Exception as exc:
            logger.warning("[Gallery] 批量查重详情发送失败，保留汇总结果：%s", type(exc).__name__)

    def _cache_similar_upload(
        self,
        event: AstrMessageEvent,
        *,
        category: str,
        suffix: str,
        image_bytes: bytes,
        fingerprint: ImageFingerprint,
    ) -> None:
        key = self._remote_delete_preview_key(event)
        with self._pending_similar_upload_lock:
            self._pending_similar_uploads[key] = {
                "created_at": time.time(),
                "category": category,
                "suffix": suffix,
                "image_bytes": image_bytes,
                "fingerprint": fingerprint,
            }

    async def _handle_force_similar_upload(self, event: AstrMessageEvent) -> None:
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        if not self._upload_once.claim(event, "force_similar_upload"):
            logger.debug("[Gallery] 同一 QQ 消息的重复强制上传入口已忽略。")
            return
        key = self._remote_delete_preview_key(event)
        with self._pending_similar_upload_lock:
            pending = self._pending_similar_uploads.get(key)
        if not pending:
            await event.send(event.plain_result("当前没有待确认的相似图片，请先执行一次 /上传<分类>。"))
            return
        if time.time() - float(pending.get("created_at", 0)) > SIMILAR_UPLOAD_CONFIRM_TTL:
            with self._pending_similar_upload_lock:
                self._pending_similar_uploads.pop(key, None)
            await event.send(event.plain_result("相似图片确认已过期，请重新上传检查。"))
            return

        category = str(pending["category"])
        category_dir = self._resolve_existing_category_dir(category)
        if category_dir is None:
            await event.send(event.plain_result(f"分类【{category}】已不存在，无法强制上传。"))
            return
        image_bytes = bytes(pending["image_bytes"])
        fingerprint = pending["fingerprint"]
        remote_checked, remote_records, remote_max_index = await asyncio.to_thread(
            self._prepare_remote_upload_guard, category
        )
        if not remote_checked:
            await event.send(event.plain_result("远程查重失败，本次强制上传未执行。"))
            return
        target, decision = self._store_unique_image(
            category_dir,
            category,
            str(pending["suffix"]),
            image_bytes,
            remote_records=remote_records,
            remote_checked=True,
            min_index=remote_max_index + 1,
            force_similar=True,
            fingerprint=fingerprint,
        )
        if target is None:
            with self._pending_similar_upload_lock:
                self._pending_similar_uploads.pop(key, None)
            await self._send_upload_decision_hint(
                event, decision, pending_image_bytes=image_bytes
            )
            return
        committed = await asyncio.to_thread(
            self._push_staged_upload_transaction, [target], category
        )
        if not committed:
            await event.send(event.plain_result("远程上传或感知索引更新失败，已执行一致性补偿，请立即同步核对状态。"))
            return
        with self._pending_similar_upload_lock:
            self._pending_similar_uploads.pop(key, None)
        await self._send_chat_upload_success(
            event, f"已确认相似图片并强制上传为 #{target.stem}。", 1
        )

    async def _send_chat_upload_success(
        self, event: AstrMessageEvent, summary: str, accepted_count: int
    ) -> None:
        """Thank only QQ command uploaders, after a successful upload commit.

        The existing success/failure details remain visible. Web/API uploads
        never call this method. An unreadable counter must not overwrite data.
        """
        identity = qq_upload_sender(event) if accepted_count > 0 else None
        if identity is None:
            await event.send(event.plain_result(summary))
            return

        sender_id, is_group = identity
        try:
            total = self.qq_contributions.add(sender_id, accepted_count)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            logger.error(
                "[Gallery] QQ 贡献统计写入失败（保留已有数据）：%s",
                type(exc).__name__,
            )
            await event.send(event.plain_result(
                summary + "\n感谢你为画廊添图！贡献统计暂不可用，请管理员检查统计文件。"
            ))
            return

        thanks = (
            f"{summary}\n"
            f"谢谢你为画廊贡献了 {accepted_count} 张图片！"
            f"目前累计贡献 {total} 张，感谢分享～"
        )
        if is_group:
            try:
                from astrbot.api.message_components import At, Plain
                await event.send(event.chain_result([At(qq=sender_id), Plain(" " + thanks)]))
                return
            except Exception as exc:
                logger.warning("[Gallery] 发送 QQ @感谢消息失败：%s", type(exc).__name__)
        await event.send(event.plain_result(thanks))

    async def _handle_upload(self, event: AstrMessageEvent, category: str):
        if not self._is_allowed(event):
            await event.send(event.plain_result("没有权限执行此操作。"))
            return
        if not self._upload_once.claim(event, "upload"):
            logger.debug("[Gallery] 同一 QQ 消息的重复上传入口已忽略。")
            return
        category_dir = self._resolve_existing_category_dir(category)
        if not category_dir:
            await event.send(
                event.plain_result(
                    f"分类【{category}】不存在，请先使用 /创建{category} 创建分类。"
                )
            )
            return

        # Start only after permission, category and duplicate-delivery checks.
        # Slow extraction / remote I/O can otherwise look like an ignored command.
        notice_done = asyncio.Event()

        async def notify_if_slow() -> None:
            try:
                await asyncio.wait_for(notice_done.wait(), timeout=UPLOAD_ACK_DELAY_SECONDS)
                return
            except asyncio.TimeoutError:
                pass
            if notice_done.is_set():
                return
            try:
                await asyncio.wait_for(
                    event.send(event.plain_result(
                        f"🌸 已收到投稿请求（{category_dir.name}），正在检查图片并同步画廊。"
                        "完成后会统一回复结果，无需重复发送命令～"
                    )),
                    timeout=5.0,
                )
            except Exception as exc:
                # An acknowledgement must never interrupt the upload transaction.
                logger.warning("[Gallery] 上传受理提示发送失败：%s", type(exc).__name__)

        notice_task = asyncio.create_task(notify_if_slow())

        async def stop_notice() -> None:
            notice_done.set()
            # Wait for an in-flight notice before sending the final result.
            await notice_task

        try:
            all_images = await self._get_reply_images(event)
            if not all_images:
                await stop_notice()
                await event.send(event.plain_result("请先回复图片、多图或合并转发聊天记录，再发送 /上传<分类>。"))
                return
            is_batch = len(all_images) > 1
            overflow_count = max(0, len(all_images) - UPLOAD_BATCH_MAX)
            if overflow_count:
                all_images = all_images[:UPLOAD_BATCH_MAX]

            category_name = category_dir.name
            remote_checked, remote_records, remote_max_index = await asyncio.to_thread(
                self._prepare_remote_upload_guard, category_name
            )
            if not remote_checked:
                await stop_notice()
                await event.send(
                    event.plain_result(
                        "远程查重失败，为避免本地和 GitHub 查重状态不一致，本次没有放行上传。"
                    )
                )
                return

            uploaded: list[str] = []
            staged_paths: list[Path] = []
            exact_count = 0
            similar_count = 0
            invalid_count = 0
            compressed_count = 0
            batch_candidates: list[tuple[str, bytes]] = []
            batch_candidate_names: list[str] = []
            batch_candidate_positions: list[int] = []
            similar_positions: list[int] = []
            batch_conflicts: list[tuple] = []
            for source_position, (source_path, image_bytes) in enumerate(all_images, start=1):
                try:
                    image_bytes, was_compressed = compress_large_upload_image(image_bytes)
                    if was_compressed:
                        compressed_count += 1
                    validated = validate_image_payload(image_bytes)
                except (UploadPayloadTooLarge, ValueError):
                    invalid_count += 1
                    continue
                batch_candidates.append((validated.extension, validated.content))
                batch_candidate_names.append(Path(source_path).name)
                batch_candidate_positions.append(source_position)

            outcomes = self._store_unique_image_batch(
                category_dir,
                category_name,
                batch_candidates,
                remote_records=remote_records,
                remote_checked=True,
                min_index=remote_max_index + 1,
                stop_on_similar=False,
            )
            for candidate_index, ((suffix, image_bytes), (target_path, decision)) in enumerate(
                zip(batch_candidates, outcomes)
            ):
                pending_name = (
                    batch_candidate_names[candidate_index]
                    if candidate_index < len(batch_candidate_names)
                    else None
                )
                if target_path is None:
                    if decision.reason == "exact_duplicate":
                        exact_count += 1
                        if is_batch:
                            match = getattr(decision, "exact_match", None)
                            if match is not None:
                                batch_conflicts.append((batch_candidate_positions[candidate_index], match, True, image_bytes))
                        else:
                            await stop_notice()
                            await self._send_upload_decision_hint(
                                event,
                                decision,
                                pending_image_bytes=image_bytes,
                                pending_name=pending_name,
                            )
                        continue
                    if decision.reason == "similar":
                        similar_count += 1
                        if is_batch:
                            # Batch uploads never create an ambiguous force-confirmation
                            # or send comparison cards. Re-submit individually to review.
                            similar_positions.append(batch_candidate_positions[candidate_index])
                            matches = getattr(decision, "similar_matches", ())
                            if matches:
                                batch_conflicts.append((batch_candidate_positions[candidate_index], matches[0], False, image_bytes))
                            continue
                        self._cache_similar_upload(
                            event,
                            category=category_name,
                            suffix=suffix,
                            image_bytes=image_bytes,
                            fingerprint=decision.fingerprint,
                        )
                        await stop_notice()
                        await self._send_upload_decision_hint(
                            event,
                            decision,
                            pending_image_bytes=image_bytes,
                            pending_name=pending_name,
                        )
                        # One pending candidate per user/session keeps /强制上传 unambiguous.
                        break
                    continue

                staged_paths.append(target_path)

            if staged_paths:
                committed = await asyncio.to_thread(
                    self._push_staged_upload_transaction, staged_paths, category_name
                )
                if not committed:
                    await stop_notice()
                    await event.send(event.plain_result("远程上传事务失败，已执行一致性补偿，请立即同步核对状态。"))
                    return
                uploaded = [path.name for path in staged_paths]

            parts = [f"成功上传 {len(uploaded)} 张到【{category_name}】"]
            if exact_count:
                parts.append(f"完全重复 {exact_count} 张已拦截")
            if similar_count:
                if is_batch:
                    positions = "、".join(str(n) for n in similar_positions[:8])
                    if similar_count > 8:
                        positions += " 等"
                    parts.append(
                        f"相似图片 {similar_count} 张已跳过（提取顺序：第 {positions} 张），"
                        "如需确认请单独引用对应图片重新上传"
                    )
                else:
                    parts.append("1 张相似图片等待 /强制上传 确认")
            if batch_conflicts:
                parts.append("查重详情将集中发送（转发失败时仅保留本汇总）")
            if compressed_count:
                parts.append(f"已自动压缩大图 {compressed_count} 张")
            if invalid_count:
                parts.append(f"无效或过大 {invalid_count} 张已跳过")
            if overflow_count:
                parts.append(f"超过单次 {UPLOAD_BATCH_MAX} 张上限，剩余 {overflow_count} 张未处理")
            await stop_notice()
            await self._send_chat_upload_success(
                event, "；".join(parts) + "。", len(uploaded)
            )
            if batch_conflicts:
                await self._send_batch_upload_comparisons(event, batch_conflicts)
        finally:
            await stop_notice()

    async def _handle_delete(self, event: AstrMessageEvent, numbers: list[int]):
        deleted_names: list[str] = []
        missing_numbers: list[str] = []

        failed_names: list[str] = []
        for index in numbers:
            image_path = self._find_by_index(index)
            if not image_path:
                missing_numbers.append(str(index))
                continue
            if await self._delete_image_consistently(
                image_path, image_path.parent.name
            ):
                deleted_names.append(image_path.name)
            else:
                failed_names.append(image_path.name)

        message_parts: list[str] = []
        if deleted_names:
            message_parts.append(f"已删除：{'、'.join(deleted_names)}")
        if missing_numbers:
            message_parts.append(f"未找到：{'、'.join(missing_numbers)}")
        if failed_names:
            message_parts.append(
                f"删除失败并已保留本地文件：{'、'.join(failed_names)}"
            )
        if message_parts:
            message = "\n".join(message_parts)
        else:
            message = "没有可删除的图片或表情包。"

        await event.send(event.plain_result(message))


    def _remap_hash_index(self, plan: tuple[RenameStep, ...]) -> None:
        """Compatibility delegate; GallerySync owns renumber state remapping."""
        return self.sync.remap_renumber_state(plan)

    def _stage_local_renumber(
        self, plan: tuple[RenameStep, ...]
    ) -> list[tuple[Path, Path, Path]]:
        """Compatibility delegate; GallerySync owns rollbackable local staging."""
        return self.sync.stage_local_renumber(plan)

    @staticmethod
    def _rollback_local_renumber(staged: list[tuple[Path, Path, Path]]) -> None:
        return GallerySync.rollback_local_renumber(staged)

    @staticmethod
    def _finish_local_renumber(staged: list[tuple[Path, Path, Path]]) -> None:
        return GallerySync.finish_local_renumber(staged)

    def _github_commit_renumber(
        self,
        plan: tuple[RenameStep, ...],
        tree: list[dict],
        manifest_payload: bytes,
        *,
        expected_head_sha: str,
        base_tree_sha: str,
    ) -> dict[str, object]:
        """Compatibility delegate; GallerySync owns the GitHub renumber commit."""
        return self.sync.commit_github_renumber(
            plan,
            tree,
            manifest_payload,
            expected_head_sha=expected_head_sha,
            base_tree_sha=base_tree_sha,
        )


    def _renumber_gallery_consistently_sync(self) -> dict:
        """Compatibility delegate; GallerySync owns consistent renumber orchestration."""
        return self.sync.renumber_gallery_consistently()

    async def _renumber_gallery_consistently(self) -> dict:
        return await asyncio.to_thread(self._renumber_gallery_consistently_sync)

    @staticmethod
    def _format_renumber_report(report: dict) -> str:
        return _format_renumber_report_impl(report)

    async def _repair_duplicate_numbers(self) -> dict:
        return await asyncio.to_thread(self.sync.repair_duplicate_numbers)

    @staticmethod
    def _format_duplicate_repair_report(report: dict) -> str:
        if not report.get("ok"):
            return str(report.get("error") or "编号冲突修复失败，请检查状态。")
        count = int(report.get("renamed", 0))
        if not count:
            return "未发现重复数字编号，无需修改。"
        scope = "本地与 GitHub" if report.get("remote") else "本地"
        lines = [f"编号冲突修复完成：{scope}共修复 {count} 张，其他图片编号保持不变。"]
        mapping = report.get("mapping", [])
        lines.extend(f"{old} → {new}" for old, new in mapping[:20])
        if len(mapping) > 20:
            lines.append(f"另有 {len(mapping) - 20} 条修复记录。")
        return "\n".join(lines)

    async def _normalize_gallery_tree(self) -> int:
        """Local-only compact normalizer used when Git synchronization is disabled."""
        report = await asyncio.to_thread(self._renumber_gallery_consistently_sync)
        return int(report.get("renamed", 0)) if report.get("ok") else 0

    async def _build_category_collage(self, category: str, images: list[Path]) -> Path | None:
        try:
            from PIL import Image as PILImage
            from PIL import ImageDraw, ImageFont, ImageOps
        except Exception:
            logger.error("缺少 Pillow 依赖，无法生成看全部拼图")
            return None

        if not images:
            return None

        indexed_images = sorted(
            [
                (int(path.stem), path)
                for path in images
                if path.stem.isdigit()
            ],
            key=lambda item: item[0],
        )
        if not indexed_images:
            indexed_images = [(idx + 1, path) for idx, path in enumerate(images)]

        scale = self.view_all_collage_scale if self.view_all_collage_compress else 1.0
        thumb_size = max(96, int(round(220 * scale)))
        label_height = max(24, int(round(36 * scale)))
        padding = max(12, int(round(24 * scale)))
        gap = max(8, int(round(18 * scale)))
        cols = min(5, max(1, math.ceil(math.sqrt(len(indexed_images)))))
        rows = math.ceil(len(indexed_images) / cols)
        cell_w = thumb_size
        cell_h = thumb_size + label_height
        canvas_w = padding * 2 + cols * cell_w + (cols - 1) * gap
        canvas_h = padding * 2 + rows * cell_h + (rows - 1) * gap

        canvas = PILImage.new("RGB", (canvas_w, canvas_h), (248, 248, 248))
        drawer = ImageDraw.Draw(canvas)
        font_size = max(18, int(round(28 * scale)))
        font = _load_collage_font(font_size, self.collage_font_path) or ImageFont.load_default()

        for pos, (index, image_path) in enumerate(indexed_images):
            row = pos // cols
            col = pos % cols
            x = padding + col * (cell_w + gap)
            y = padding + row * (cell_h + gap)

            drawer.rectangle(
                [x - 2, y - 2, x + thumb_size + 2, y + thumb_size + 2],
                fill=(232, 232, 232),
            )

            try:
                with PILImage.open(image_path) as img:
                    rgb_img = img.convert("RGB")
                    preview = ImageOps.contain(
                        rgb_img,
                        (thumb_size, thumb_size),
                        method=PILImage.Resampling.LANCZOS,
                    )
            except Exception as exc:
                logger.warning(f"拼图读取失败 {image_path}: {exc}")
                drawer.rectangle([x, y, x + thumb_size, y + thumb_size], fill=(250, 220, 220))
                drawer.text((x + 8, y + 8), "加载失败", fill=(120, 20, 20), font=font)
            else:
                offset_x = x + (thumb_size - preview.width) // 2
                offset_y = y + (thumb_size - preview.height) // 2
                drawer.rectangle([x, y, x + thumb_size, y + thumb_size], fill=(255, 255, 255))
                canvas.paste(preview, (offset_x, offset_y))

            label = f"#{index}"
            label_y = y + thumb_size + max(4, int(round(5 * scale)))
            drawer.text((x + max(6, int(round(8 * scale))), label_y), label, fill=(25, 25, 25), font=font)

        output_dir = self._prepare_generated_output_dir()
        output_path = output_dir / f"{_sanitize_component(category)}_all_{int(time.time() * 1000)}.png"
        canvas.save(
            output_path,
            format="PNG",
            optimize=self.view_all_collage_compress,
            compress_level=9 if self.view_all_collage_compress else 6,
        )
        return output_path

    async def _build_category_list_image(self, categories: list[str]) -> Path | None:
        if not categories:
            return None

        output_dir = self._prepare_generated_output_dir()
        output_path = output_dir / f"category_list_{int(time.time() * 1000)}.png"
        entries = [
            _build_category_card_entry(
                category,
                self.category_aliases,
                self._iter_category_images(category),
            )
            for category in categories
        ]
        decoration = Path(__file__).resolve().parent / "assets" / "p2.png"
        try:
            return _render_category_list_poster(
                entries,
                output_path,
                font_path=self.collage_font_path,
                decoration_path=decoration,
            )
        except Exception as exc:
            logger.error(f"生成分类列表图片失败: {exc}")
            return None

    async def _build_aliases_image(self) -> Path | None:
        aliases = sorted(self.category_aliases.items(), key=lambda item: (item[1].lower(), item[0].lower()))
        if not aliases:
            return None

        grouped: dict[str, list[str]] = {}
        for alias, category in aliases:
            grouped.setdefault(category, []).append(alias)

        output_dir = self._prepare_generated_output_dir()
        output_path = output_dir / f"alias_list_{int(time.time() * 1000)}.png"
        decoration = Path(__file__).resolve().parent / "assets" / "p2.png"
        try:
            return _render_aliases_poster(
                grouped,
                output_path,
                font_path=self.collage_font_path,
                decoration_path=decoration,
            )
        except Exception as exc:
            logger.error(f"生成昵称列表图片失败: {exc}")
            return None

    async def _build_help_image(self, detailed: bool = False) -> Path | None:
        try:
            from PIL import Image as PILImage
            from PIL import ImageDraw, ImageFont
        except Exception:
            logger.error("缺少 Pillow 依赖，无法生成帮助图片")
            return None

        if detailed:
            help_sections = [
                (
                    "日常查看",
                    "浏览、编号检索和最近上传都在这里",
                    [
                        ("/查看画廊 / /分类列表", "以图片卡片形式查看所有分类"),
                        (f"{self._view_command_prefix()}看看<分类> / {self._view_command_prefix()}查看<分类>", "随机返回该分类的一张图片或表情包"),
                        (f"{self._view_command_prefix()}看看<分类> N", f"随机返回 N 张，数量前空格可省略，支持 3张 或 3 张，最多 {self.view_multiple_max} 张"),
                        (f"{self._view_command_prefix()}看随机图片 N", f"只从名字含「图片」的分类随机抽取，默认 1 张，最多 {self.view_multiple_max} 张"),
                         ("/抽表情 N", f"从全图库随机抽取，默认 1 张，最多 {self.view_multiple_max} 张"),
                        (f"{self._view_command_prefix()}看全部<分类> / {self._view_command_prefix()}看所有<分类>", "生成分类总览图；也支持 查看全部、查看所有、看看全部、看看所有"),
                        (f"{self._view_command_prefix()}看看123 / #123", "按编号直接查看；#数字快捷前缀在两种模式均可用"),
                        (f"{self._view_command_prefix()}看100-110 / #100-110", f"范围支持空格、至、到、～，最多 {VIEW_RANGE_MAX} 张"),
                        ("/看最近上传 N", "查看最近上传的图片；可省略 N，快捷 /看最近"),
                        ("/昵称列表", "查看当前分类昵称映射"),
                        ("/画廊帮助", "查看简洁版帮助；使用 /画廊帮助详细查看本页"),
                    ],
                ),
                (
                    "内容管理",
                    "会改变本地图库内容，操作前看准分类和编号",
                    [
                        ("/创建<分类>", "创建新的分类文件夹"),
                        ("/上传<分类>", f"回复图片、多图或合并转发后上传，最多 {UPLOAD_BATCH_MAX} 张；快捷 /sz"),
                        ("/查看贡献", "QQ 群和私聊查看自己累计贡献了多少张图片"),
                        ("/贡献榜 / /查看贡献榜", "以贡献榜海报查看全图库累计投稿前 10 名及自己的排名"),
                        ("/删除123", "删除指定编号的图片或表情包"),
                        ("/迁移图片 原分类 目标分类 12,15-17", "预览迁移；/确认迁移图片 N 二次确认，保留原编号"),
                        ("/强制上传", "仅确认被感知查重拦截的相似图片；完全重复不可绕过"),
                    ],
                ),
                (
                    "WebUI 图片迁移",
                    "需登录 WebUI；保留原图与编号，GitHub 同步需一致，Gitee 同步暂不支持",
                    [
                        ("打开图库管理", "AstrBot WebUI → 插件管理 → Airi Gallery → 图库管理"),
                        ("单张移动", "在图片上点「移动」；可选已有分类或输入新分类"),
                        ("批量移动", "勾选图片或「选择本页」，同分类支持跨页，最多 50 张"),
                        ("看图再确认", "先点「预览迁移」核对缩略图，点图可放大；5 分钟内二次确认"),
                    ],
                ),
                (
                    "维护与同步",
                    "批量整理或访问远程仓库，建议管理员使用",
                    [
                        ("/去重图库", "扫描并删除重复图片，可追加分类名只清理单个分类"),
                        ("/导入图库", "重新扫描 gallery 并整理数字编号"),
                        ("/修复编号冲突", "只修复重复编号，保留其他编号"),
                        ("/画廊检查", "只读检查配置、权限、远程连接和插件更新"),
                        ("/立即同步", "立即从远程仓库拉取新增图片；别名 /同步远程"),
                        ("/推送到远程", "快速推送本地新增或变更图片，已存在则跳过"),
                        ("/推送本地删除", "预览本地已删除、云端仍存在的图片，不会立即执行"),
                        ("/确认推送本地删除 N", "5 分钟内按准确数量确认；执行前再次核对本地状态与远程 SHA"),
                        ("/取消推送", "取消正在进行的批量推送"),
                    ],
                ),
            ]
        else:
            prefix = self._view_command_prefix()
            help_sections = [
                (
                    "最常用的看图命令",
                    "记住下面几条，就能找到并发送想要的图片",
                    [
                        ("/查看画廊", "查看所有分类，先找到想看的角色或主题"),
                        (f"{prefix}看看<分类> / {prefix}查看<分类>", "随机发送该分类的一张图片或表情包"),
                        (f"{prefix}看看<分类> N", f"随机发送 N 张；例如 {prefix}看分类3张，最多 {self.view_multiple_max} 张"),
                        (f"{prefix}看全部<分类> / {prefix}查看全部<分类>", "生成该分类总览图，方便按编号挑选"),
                        (f"{prefix}看看123 / #123", "按编号发送；#123-125 连续查看"),
                        (f"{prefix}看随机图片 N", f"名字含「图片」的分类随机抽取，默认 1 张，最多 {self.view_multiple_max} 张"),
                         ("/抽表情 N", f"从全图库随机抽取 N 张；不写数字默认 1 张，最多 {self.view_multiple_max} 张"),
                        ("/看最近上传 N", "查看最近上传的图片；不写数字默认 10 张"),
                    ],
                ),
                (
                    "上传与更多帮助",
                    "管理命令按需使用，其他功能可以查看详细版",
                    [
                        ("/上传<分类>", "回复图片投稿；/查看贡献 查本人，/贡献榜 看排行"),
                        ("WebUI 图库管理", "在 AstrBot 插件管理打开 Airi Gallery，可看缩略图后移动图片"),
                        ("/画廊帮助详细", "查看完整的浏览、管理、删除和远程同步命令"),
                    ],
                ),
            ]

        output_dir = self._prepare_generated_output_dir()
        output_path = output_dir / f"help_{'detail' if detailed else 'quick'}_{int(time.time() * 1000)}.png"
        decoration = Path(__file__).resolve().parent / "assets" / "p1.png"
        try:
            return _render_help_poster(
                help_sections,
                output_path,
                mode_text=self._get_view_command_mode_text(),
                llm_enabled=self.llm_tool_enabled,
                title_text="Airi 画廊完整指南" if detailed else "Airi 画廊速查",
                subtitle_text=(
                    "完整指南：浏览、内容管理、WebUI 图片迁移与远程同步"
                    if detailed
                    else "新手先看常用命令；管理与维护功能放在详细版"
                ),
                font_path=self.collage_font_path,
                decoration_path=decoration,
            )
        except Exception as exc:
            logger.error(f"生成帮助图片失败: {exc}")
            return None

