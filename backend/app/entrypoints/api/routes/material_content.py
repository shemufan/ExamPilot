import os
import re
from pathlib import Path
from urllib.parse import quote

import anyio
from fastapi import Request, Response
from starlette.responses import StreamingResponse

from app.application.errors import ContractError
from app.application.ports.materials import MaterialFile
from app.entrypoints.api.errors import error_response

_RANGE = re.compile(r"([0-9]*)-([0-9]*)", re.ASCII)


def _byte_ranges(header: str, size: int) -> list[tuple[int, int]]:
    unit, sep, spec = header.partition("=")
    if not sep or unit.strip().lower() != "bytes":
        raise ContractError("BAD_REQUEST", "Range 请求头必须指定字节范围。")
    ranges: list[tuple[int, int]] = []
    for part in spec.split(","):
        match = _RANGE.fullmatch(part.strip())
        if match is None or not any(match.groups()):
            raise ContractError("BAD_REQUEST", "Range 请求头格式无效。")
        first, last = match.groups()
        try:
            if first:
                start = int(first)
                end = int(last) + 1 if last else size
                if last and end <= start:
                    raise ContractError("BAD_REQUEST", "Range 的结束位置早于起始位置。")
            else:
                start, end = max(0, size - int(last)), size
        except ValueError:
            raise ContractError("BAD_REQUEST", "Range 的字节位置无效。") from None
        end = min(end, size)
        if start < end:
            ranges.append((start, end))

    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


async def material_pdf_response(
    request: Request, metadata: MaterialFile, path: Path, range_header: str | None
) -> Response:
    size = metadata.size_bytes
    ranges = [(0, size)] if range_header is None else _byte_ranges(range_header, size)
    if len(ranges) > 1:
        # The contract serves PDF bytes directly. Use the full representation for disjoint ranges.
        range_header, ranges = None, [(0, size)]
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, no-store",
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(metadata.file_name, safe='')}",
    }
    try:
        raw_file = await anyio.to_thread.run_sync(path.open, "rb")
    except FileNotFoundError:
        raise ContractError("INVALID_STATE", "资料原始文件尚不可读取。") from None
    except OSError:
        raise ContractError("SERVICE_UNAVAILABLE", "资料存储暂不可用。", True) from None
    file = anyio.wrap_file(raw_file)
    try:
        actual_size = os.fstat(raw_file.fileno()).st_size
    except OSError:
        await file.aclose()
        raise ContractError("SERVICE_UNAVAILABLE", "资料存储暂不可用。", True) from None
    if actual_size != size:
        await file.aclose()
        raise ContractError("INVALID_STATE", "资料原始文件大小与登记记录不符。")

    if not ranges:
        await file.aclose()
        response = error_response(request, 416, "INVALID_INPUT", "请求范围超出文件大小。")
        response.headers["Content-Range"] = f"bytes */{size}"
        response.headers["Cache-Control"] = "private, no-store"
        return response

    status_code = 200 if range_header is None else 206
    start, end = ranges[0]
    headers["Content-Length"] = str(end - start)
    if status_code == 206:
        headers["Content-Range"] = f"bytes {start}-{end - 1}/{size}"

    async def read_pdf():
        async with file:
            await file.seek(start)
            remaining = end - start
            while remaining:
                block = await file.read(min(65536, remaining))
                if not block:
                    break
                remaining -= len(block)
                yield block

    return StreamingResponse(
        read_pdf(), status_code=status_code, media_type="application/pdf", headers=headers
    )
