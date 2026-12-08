import asyncio
from io import BytesIO

import pymupdf
import pytest

from app.application.errors import ContractError
from app.application.ports.materials import UploadedPdf
from app.infrastructure.storage.material_files import PrivateMaterialFiles


def test_private_pdf_staging_cleans_failed_validation(tmp_path):
    files = PrivateMaterialFiles(tmp_path)

    async def exercise():
        with pytest.raises(ContractError, match="PDF 文件头"):
            await files.stage(UploadedPdf("bad.pdf", "application/pdf", BytesIO(b"fake")))
        assert not list(tmp_path.rglob("*.part"))

        with pymupdf.open() as document:
            for _ in range(51):
                document.new_page()
            body = document.tobytes()
        with pytest.raises(ContractError) as error:
            await files.stage(UploadedPdf("too-many.pdf", "application/pdf", BytesIO(body)))
        assert error.value.code == "LIMIT_EXCEEDED"
        assert not list(tmp_path.rglob("*.part"))

    asyncio.run(exercise())
