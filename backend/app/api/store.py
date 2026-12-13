"""知络资料与题库商城 API：浏览筛选、详情预览、一键下载导入、卸载管理、按需取题、用户自导与远程目录配置。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..store import catalog_store

router = APIRouter(prefix="/api/store", tags=["store"])


class InstallPackIn(BaseModel):
    target_set_id: str | None = None
    target_kb_id: str | None = None


class TranslatePackIn(BaseModel):
    target_lang: str = "zh-CN"
    question_ids: list[str] | None = None
    limit: int = Field(20, ge=1, le=60)
    force: bool = False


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


@router.get("/packs/{pack_id}")
async def get_store_pack_detail(pack_id: str) -> dict[str, Any]:
    try:
        return await catalog_store.get_pack_detail(pack_id)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None


@router.post("/packs/{pack_id}/install")
async def install_store_pack(pack_id: str, body: InstallPackIn | None = None) -> dict[str, Any]:
    b = body or InstallPackIn()
    try:
        return await catalog_store.install_pack(pack_id, target_set_id=b.target_set_id, target_kb_id=b.target_kb_id)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    except catalog_store.RemoteFetchError as e:
        raise HTTPException(e.status_code, str(e)) from None
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from None


@router.delete("/packs/{pack_id}/install")
def remove_store_pack(pack_id: str) -> dict[str, Any]:
    try:
        return catalog_store.remove_pack(pack_id)
    except KeyError as e:
        raise HTTPException(404, str(e)) from None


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
        )
    except KeyError as e:
        raise HTTPException(404, str(e)) from None
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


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
        raise HTTPException(400, str(e)) from None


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
        raise HTTPException(400, str(e)) from None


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
                raise HTTPException(413, f"文件 {f.filename or ''} 超过 32MB 上限")
        payload.append((f.filename or "document.txt", bytes(buf)))
    if not payload:
        raise HTTPException(400, "请至少选择一个资料文件")
    try:
        return await catalog_store.import_user_documents(kb_name=kb_name, kb_id=kb_id, files=payload)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/remote-indexes")
def list_remote_indexes() -> dict[str, Any]:
    return {"indexes": catalog_store.get_remote_indexes()}


@router.put("/remote-indexes")
def update_remote_indexes(body: RemoteIndexesIn) -> dict[str, Any]:
    try:
        saved = catalog_store.save_remote_indexes(body.indexes)
        return {"ok": True, "indexes": saved}
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/assets/{pack_id}/{rel_path:path}")
def get_pack_asset(pack_id: str, rel_path: str):
    fpath = catalog_store.resolve_pack_asset(pack_id, rel_path)
    if not fpath:
        raise HTTPException(404, "资源文件不存在")
    return FileResponse(fpath)
