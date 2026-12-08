import asyncio
import logging
import unicodedata
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pymupdf

from app.application.errors import ContractError
from app.application.ports.materials import MAX_PDF_BYTES, MAX_PDF_PAGES, StagedPdf, UploadedPdf

logger = logging.getLogger(__name__)


def _display_name(raw: str) -> str:
    name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if not unicodedata.category(char).startswith("C"))
    return unicodedata.normalize("NFC", name).strip()[:2000] or "document.pdf"


class PrivateMaterialFiles:
    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, material_id: str) -> Path:
        return self.root / f"{material_id}.pdf"

    def _staged_path(self, material_id: str) -> Path:
        return self.root / ".staging" / f"{material_id}.part"

    async def stage(self, upload: UploadedPdf) -> StagedPdf:
        material_id = str(uuid4())
        task = asyncio.create_task(asyncio.to_thread(self._stage, material_id, upload))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            await asyncio.gather(task, return_exceptions=True)
            await self.discard_staged(material_id)
            raise

    def _stage(self, material_id: str, upload: UploadedPdf) -> StagedPdf:
        mime = (upload.content_type or "").partition(";")[0].strip().lower()
        if mime not in {"", "application/pdf", "application/octet-stream"}:
            raise ContractError("UNSUPPORTED_MEDIA_TYPE", "只支持 PDF 资料。")

        path = self._staged_path(material_id)
        digest = sha256()
        size = 0
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as target:
                block = upload.stream.read(65536)
                if not block.startswith(b"%PDF-"):
                    raise ContractError("INVALID_PDF", "文件缺少有效的 PDF 文件头。")
                while block:
                    size += len(block)
                    if size > MAX_PDF_BYTES:
                        raise ContractError(
                            "FILE_TOO_LARGE",
                            "单份 PDF 不能超过 20 MiB。",
                            details={"sizeBytes": size, "maxBytes": MAX_PDF_BYTES},
                        )
                    digest.update(block)
                    target.write(block)
                    block = upload.stream.read(65536)

            try:
                with pymupdf.open(path, filetype="pdf") as pdf:
                    if pdf.needs_pass or not pdf.is_pdf or pdf.page_count == 0:
                        raise ContractError("INVALID_PDF", "PDF 已加密或没有可读取的页面。")
                    pages = pdf.page_count
            except (RuntimeError, ValueError):
                raise ContractError("INVALID_PDF", "无法打开此 PDF。") from None
            if pages > MAX_PDF_PAGES:
                raise ContractError(
                    "LIMIT_EXCEEDED",
                    "单份 PDF 不能超过 50 页。",
                    details={"field": "pageCount", "limit": MAX_PDF_PAGES, "actual": pages},
                )
            return StagedPdf(
                material_id, _display_name(upload.file_name), size, pages, digest.digest()
            )
        except Exception as error:
            self._discard(path)
            if isinstance(error, OSError):
                raise ContractError("SERVICE_UNAVAILABLE", "资料存储暂不可用。", True) from None
            raise

    async def promote(self, material_id: str) -> None:
        task = asyncio.create_task(
            asyncio.to_thread(self._staged_path(material_id).replace, self.path(material_id))
        )
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            await asyncio.gather(task, return_exceptions=True)
            raise
        except OSError:
            raise ContractError("SERVICE_UNAVAILABLE", "资料存储暂不可用。", True) from None

    @staticmethod
    def _discard(path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            logger.warning("material_file_cleanup_failed error_type=%s", type(error).__name__)

    async def discard_staged(self, material_id: str) -> None:
        await asyncio.to_thread(self._discard, self._staged_path(material_id))

    async def discard_final(self, material_id: str) -> None:
        await asyncio.to_thread(self._discard, self.path(material_id))

    async def exists(self, material_id: str) -> bool:
        return await asyncio.to_thread(self.path(material_id).is_file)

    async def remove(self, material_id: str) -> None:
        await asyncio.to_thread(self.path(material_id).unlink, missing_ok=True)
