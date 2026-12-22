"""知络资料与题库商城 API：浏览筛选、详情预览、一键下载导入、卸载管理、按需取题、用户自导与远程目录配置。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..errors import AppError, reraise_app_error
from ..providers.base import BudgetExceededError
from ..store import catalog_store, pack_splitter, public_extractor

router = APIRouter(prefix="/api/store", tags=["store"])


class InstallPackIn(BaseModel):
    target_set_id: str | None = None
    target_kb_id: str | None = None


class TranslatePackIn(BaseModel):
    target_lang: str = ""
    question_ids: list[str] | None = None
    limit: int = Field(20, ge=1, le=60)
    force: bool = False
    confirm_batch: bool = False


class SelectQuestionsIn(BaseModel):
    subject: str = ""
    stage: str = ""
    difficulty: str = ""
    qtype: str = ""
    origin: str = ""
    language: str = ""
    limit: int = Field(20, ge=1, le=100)
    seed: int = 0
    preview: bool = True
    set_name: str = ""


class ImportQuestionsIn(BaseModel):
    set_name: str = "我导入的题库"
    set_id: str | None = None
    fmt: str = "json"
    text: str


class RemoteIndexesIn(BaseModel):
    indexes: list[dict[str, Any] | str] = Field(default_factory=list)


class PublicWebExtractIn(BaseModel):
    url: str
    title: str = ""
    stage: str = ""
    subject: str = ""
    max_items: int = Field(10, ge=1, le=30)
    extract_cards: bool = False


class UpgradePackSplitIn(BaseModel):
    pack_id: str | None = None
    dry_run: bool = False


@router.get("/catalog")
async def get_store_catalog(
    q: str = "",
    kind: str = "",
    stage: str = "",
    subject: str = "",
    difficulty: str = "",
    qtype: str = "",
    language: str = "",
    origin: str = "",
    license: str = "",
    installed_only: bool = False,
    sort: str = "recommended",
) -> dict[str, Any]:
    return await catalog_store.list_catalog(
        q=q,
        kind=kind,
        stage=stage,
        subject=subject,
        difficulty=difficulty,
        qtype=qtype,
        language=language,
        origin=origin,
        license_q=license,
        installed_only=installed_only,
        sort=sort,
    )


@router.get("/packs/upgrade-status")
def get_store_pack_upgrade_status() -> dict[str, Any]:
    return pack_splitter.get_upgrade_status()


@router.post("/packs/upgrade-split")
async def upgrade_store_legacy_pack_split(body: UpgradePackSplitIn | None = None) -> dict[str, Any]:
    b = body or UpgradePackSplitIn()
    return await pack_splitter.upgrade_legacy_monolithic_packs(pack_id=b.pack_id, dry_run=b.dry_run)


@router.get("/packs/{pack_id}")
async def get_store_pack_detail(pack_id: str) -> dict[str, Any]:
    try:
        return await catalog_store.get_pack_detail(pack_id)
    except KeyError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_STORE_PACK_NOT_FOUND")


@router.post("/packs/{pack_id}/install")
async def install_store_pack(pack_id: str, body: InstallPackIn | None = None) -> dict[str, Any]:
    b = body or InstallPackIn()
    try:
        return await catalog_store.install_pack(pack_id, target_set_id=b.target_set_id, target_kb_id=b.target_kb_id)
    except KeyError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_STORE_PACK_NOT_FOUND")
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    except catalog_store.RemoteFetchError as e:
        reraise_app_error(e, status_code=e.status_code)
    except RuntimeError as e:
        reraise_app_error(e, status_code=503, default_code="ERR_INTERNAL")


@router.post("/packs/{pack_id}/install/start")
async def start_install_store_pack(pack_id: str, body: InstallPackIn | None = None) -> dict[str, Any]:
    b = body or InstallPackIn()
    try:
        return await catalog_store.start_install_job(
            pack_id,
            target_set_id=b.target_set_id,
            target_kb_id=b.target_kb_id,
        )
    except KeyError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_STORE_PACK_NOT_FOUND")
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    except catalog_store.RemoteFetchError as e:
        reraise_app_error(e, status_code=e.status_code)
    except RuntimeError as e:
        reraise_app_error(e, status_code=503, default_code="ERR_INTERNAL")


@router.get("/downloads")
def list_store_downloads() -> dict[str, Any]:
    return catalog_store.list_download_jobs()


@router.post("/downloads/clear")
def clear_store_downloads() -> dict[str, Any]:
    return catalog_store.clear_finished_download_jobs()


@router.post("/downloads/{job_id}/cancel")
def cancel_store_download(job_id: str) -> dict[str, Any]:
    try:
        return catalog_store.cancel_download_job(job_id)
    except KeyError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_STORE_DOWNLOAD_NOT_FOUND")


@router.delete("/packs/{pack_id}/install")
def remove_store_pack(pack_id: str) -> dict[str, Any]:
    try:
        return catalog_store.remove_pack(pack_id)
    except KeyError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_STORE_PACK_NOT_FOUND")


@router.post("/packs/{pack_id}/translate/estimate")
def estimate_translate_store_pack(pack_id: str, body: TranslatePackIn | None = None) -> dict[str, Any]:
    b = body or TranslatePackIn()
    try:
        return catalog_store.estimate_pack_translation(
            pack_id,
            target_lang=b.target_lang,
            question_ids=b.question_ids,
            limit=b.limit,
            force=b.force,
        )
    except KeyError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_STORE_PACK_NOT_FOUND")
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/packs/{pack_id}/translate")
async def translate_store_pack(pack_id: str, body: TranslatePackIn | None = None) -> dict[str, Any]:
    b = body or TranslatePackIn()
    try:
        return await catalog_store.translate_pack_questions(
            pack_id,
            target_lang=b.target_lang,
            question_ids=b.question_ids,
            limit=b.limit,
            force=b.force,
            confirm_batch=b.confirm_batch,
        )
    except KeyError as e:
        reraise_app_error(e, status_code=404, default_code="ERR_STORE_PACK_NOT_FOUND")
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    except BudgetExceededError as e:
        reraise_app_error(e, status_code=429, default_code="ERR_QUOTA_EXCEEDED")


@router.post("/select")
def select_store_questions(body: SelectQuestionsIn) -> dict[str, Any]:
    try:
        return catalog_store.select_questions(
            subject=body.subject,
            stage=body.stage,
            difficulty=body.difficulty,
            qtype=body.qtype,
            origin=body.origin,
            language=body.language,
            limit=body.limit,
            seed=body.seed,
            preview=body.preview,
            set_name=body.set_name,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/import/questions")
def import_custom_questions(body: ImportQuestionsIn) -> dict[str, Any]:
    try:
        return catalog_store.import_user_questions(
            set_name=body.set_name,
            set_id=body.set_id,
            fmt=body.fmt,
            text=body.text,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.post("/import/documents")
async def import_custom_documents(
    kb_name: str = Form("我导入的学习资料"),
    kb_id: str | None = Form(None),
    files: list[UploadFile] = File(...),
) -> dict[str, Any]:
    max_file_bytes = 32 * 1024 * 1024  # 单文件 32MB 流式上限
    payload: list[tuple[str, bytes]] = []
    for f in files:
        buf = bytearray()
        while True:
            chunk = await f.read(1024 * 1024)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > max_file_bytes:
                raise AppError("ERR_FILE_TOO_LARGE", status_code=413, params={"max_mb": 32, "filename": f.filename or ""})
        payload.append((f.filename or "document.txt", bytes(buf)))
    if not payload:
        raise AppError("ERR_STORE_FILES_REQUIRED", status_code=400)
    try:
        return await catalog_store.import_user_documents(kb_name=kb_name, kb_id=kb_id, files=payload)
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/remote-indexes")
def list_remote_indexes() -> dict[str, Any]:
    return {"indexes": catalog_store.get_remote_indexes()}


@router.put("/remote-indexes")
def update_remote_indexes(body: RemoteIndexesIn) -> dict[str, Any]:
    try:
        saved = catalog_store.save_remote_indexes(body.indexes)
        return {"ok": True, "indexes": saved}
    except ValueError as e:
        reraise_app_error(e, status_code=400)


@router.get("/assets/{pack_id}/{rel_path:path}")
def get_pack_asset(pack_id: str, rel_path: str):
    fpath = catalog_store.resolve_pack_asset(pack_id, rel_path)
    if not fpath:
        raise AppError("ERR_STORE_ASSET_NOT_FOUND", status_code=404, params={"pack_id": pack_id, "path": rel_path})
    return FileResponse(fpath)


@router.get("/extract/plugins")
def list_public_extract_plugins() -> dict[str, Any]:
    return {"plugins": public_extractor.list_extractor_plugins()}


@router.post("/extract/public-web")
async def extract_public_web(body: PublicWebExtractIn) -> dict[str, Any]:
    try:
        return await public_extractor.extract_from_public_web(
            body.url,
            title=body.title,
            stage=body.stage,
            subject=body.subject,
            max_items=body.max_items,
            extract_cards=body.extract_cards,
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    except public_extractor.PublicExtractError as e:
        reraise_app_error(e, status_code=e.status_code)


@router.post("/extract/public-pdf")
async def extract_public_pdf(
    file: UploadFile = File(...),
    title: str = Form(""),
    stage: str = Form(""),
    subject: str = Form(""),
    max_items: int = Form(10),
    extract_cards: bool = Form(False),
) -> dict[str, Any]:
    buf = bytearray()
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > public_extractor.MAX_PDF_BYTES:
            raise AppError("ERR_EXTRACT_PDF_TOO_LARGE", status_code=413, params={"max_mb": 32})
    if not buf:
        raise AppError("ERR_EXTRACT_PDF_EMPTY", status_code=400)
    try:
        return public_extractor.extract_from_public_pdf(
            file.filename or "public_worksheet.pdf",
            bytes(buf),
            title=title,
            stage=stage,
            subject=subject,
            max_items=max(1, min(int(max_items or 10), 30)),
            extract_cards=bool(extract_cards),
        )
    except ValueError as e:
        reraise_app_error(e, status_code=400)
    except public_extractor.PublicExtractError as e:
        reraise_app_error(e, status_code=e.status_code)
