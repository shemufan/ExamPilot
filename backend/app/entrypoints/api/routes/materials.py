from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response, status
from pydantic import TypeAdapter, ValidationError
from python_multipart.exceptions import MultipartParseError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.application.errors import ContractError
from app.application.ports.materials import (
    MAX_PDF_BYTES,
    MAX_PDF_PAGES,
    MAX_UPLOAD_FILES,
    UploadedPdf,
)
from app.application.schemas.api.generated import (
    DeletePreview,
    DeleteResponse,
    ErrorResponse,
    JobReceipt,
    KnowledgeCreateRequest,
    KnowledgeMutationResponse,
    KnowledgePatchRequest,
    KnowledgePoint,
    KnowledgePointList,
    MaterialList,
    MaterialPagesResponse,
    ReprocessRequest,
    SearchRequest,
    SearchResponse,
    SourceRef,
    UploadReceipt,
)
from app.application.services.materials_knowledge.materials import MaterialService
from app.domain.contract_types import IdempotencyKey, Identifier
from app.entrypoints.api.dependencies import (
    SESSION_WRITE_HEADERS,
    AccountSessionRequest,
    DeleteHeaders,
    get_account_session_request,
    get_csrf_header,
    get_delete_headers,
    get_material_service,
    get_resource_revision,
    require_same_origin,
    require_same_origin_json,
)
from app.entrypoints.api.routes.material_content import material_pdf_response

router = APIRouter(prefix="/api", tags=["P0"])
_IDENTIFIER = TypeAdapter(Identifier)
_IDEMPOTENCY_KEY = TypeAdapter(IdempotencyKey)
_MAX_MULTIPART_BYTES = MAX_PDF_BYTES * MAX_UPLOAD_FILES + 65536
_UPLOAD_SCHEMA = {
    "type": "object",
    "required": ["files", "consentId", "idempotencyKey"],
    "additionalProperties": False,
    "properties": {
        "files": {
            "type": "array",
            "minItems": 1,
            "maxItems": MAX_UPLOAD_FILES,
            "items": {"type": "string", "format": "binary"},
        },
        "consentId": _IDENTIFIER.json_schema(),
        "idempotencyKey": _IDEMPOTENCY_KEY.json_schema(),
    },
}


class _BodyTooLarge(MultiPartException):
    pass


async def _bounded_body(request: Request):
    received = 0
    async for block in request.stream():
        received += len(block)
        if received > _MAX_MULTIPART_BYTES:
            raise _BodyTooLarge("Multipart body exceeded the batch size limit")
        yield block


@router.post(
    "/courses/{courseId}/materials",
    operation_id="api17",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=UploadReceipt,
    dependencies=[Depends(require_same_origin)],
    responses={
        code: {"model": ErrorResponse}
        for code in (400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
    },
    openapi_extra={
        **SESSION_WRITE_HEADERS,
        "requestBody": {
            "required": True,
            "content": {"multipart/form-data": {"schema": _UPLOAD_SCHEMA}},
        },
    },
)
async def upload_materials(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    request: Request,
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> UploadReceipt:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise ContractError("UNSUPPORTED_MEDIA_TYPE", "上传请求必须使用 multipart/form-data。")
    try:
        form = await MultiPartParser(
            request.headers, _bounded_body(request), max_files=MAX_UPLOAD_FILES, max_fields=2
        ).parse()
    except _BodyTooLarge:
        raise ContractError("FILE_TOO_LARGE", "上传请求超过批量大小上限。") from None
    except MultiPartException as error:
        if error.message.startswith("Too many files"):
            raise ContractError("LIMIT_EXCEEDED", "每次最多上传 5 份 PDF。") from None
        raise ContractError("BAD_REQUEST", "无法解析上传表单。") from None
    except MultipartParseError:
        raise ContractError("BAD_REQUEST", "无法解析上传表单。") from None

    try:
        uploads = form.getlist("files")
        consents = form.getlist("consentId")
        keys = form.getlist("idempotencyKey")
        if (
            set(form) != {"files", "consentId", "idempotencyKey"}
            or not uploads
            or not all(isinstance(file, UploadFile) for file in uploads)
            or len(consents) != 1
            or len(keys) != 1
        ):
            raise ContractError("INVALID_INPUT", "上传表单字段不符合契约。")
        try:
            consent_id = _IDENTIFIER.validate_python(consents[0], strict=True)
            idempotency_key = _IDEMPOTENCY_KEY.validate_python(keys[0], strict=True)
        except ValidationError:
            raise ContractError("INVALID_INPUT", "授权 ID 或幂等键不符合契约。") from None
        result = await service.upload(
            account.token_hash,
            csrf,
            course_id,
            consent_id,
            idempotency_key,
            [UploadedPdf(file.filename or "", file.content_type, file.file) for file in uploads],
        )
    finally:
        await form.close()
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get(
    "/courses/{courseId}/materials",
    operation_id="api18",
    response_model=MaterialList,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)},
)
async def list_materials(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> MaterialList:
    result = await service.list(account.token_hash, course_id)
    response.headers["Cache-Control"] = "no-store"
    return result


_PDF_CONTENT = {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}


@router.get(
    "/materials/{id}/content",
    operation_id="api19",
    response_class=Response,
    responses={
        200: {"content": _PDF_CONTENT},
        206: {"content": _PDF_CONTENT},
        **{
            code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 416, 422, 500, 503)
        },
    },
)
async def get_material_content(
    material_id: Annotated[Identifier, Path(alias="id")],
    request: Request,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[MaterialService, Depends(get_material_service)],
    range_header: Annotated[str | None, Header(alias="Range")] = None,
) -> Response:
    file, path = await service.content(account.token_hash, material_id)
    return await material_pdf_response(request, file, path, range_header)


@router.get(
    "/materials/{id}/pages",
    operation_id="api20",
    response_model=MaterialPagesResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 500, 503)},
)
async def get_material_pages(
    material_id: Annotated[Identifier, Path(alias="id")],
    first: Annotated[int, Query(alias="fromPage", ge=1, le=MAX_PDF_PAGES)],
    last: Annotated[int, Query(alias="toPage", ge=1, le=MAX_PDF_PAGES)],
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> MaterialPagesResponse:
    result = await service.pages(account.token_hash, material_id, first, last)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.get(
    "/courses/{courseId}/knowledge-points",
    operation_id="api21",
    response_model=KnowledgePointList,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 422, 429, 500, 503)},
)
async def list_course_knowledge_points(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[MaterialService, Depends(get_material_service)],
    included: Annotated[bool | None, Query()] = None,
) -> KnowledgePointList:
    result = await service.list_knowledge_points(account.token_hash, course_id, included)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.post(
    "/courses/{courseId}/knowledge-points",
    operation_id="api22",
    status_code=201,
    response_model=KnowledgePoint,
    dependencies=[Depends(require_same_origin_json)],
    responses={
        code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 500, 503)
    },
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def create_knowledge_point(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    payload: KnowledgeCreateRequest,
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> KnowledgePoint:
    result = await service.create_knowledge_point(account.token_hash, csrf, course_id, payload)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.delete(
    "/knowledge-points/{id}",
    operation_id="api65",
    status_code=204,
    response_class=Response,
    dependencies=[Depends(require_same_origin)],
    responses={
        code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 500, 503)
    },
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def delete_knowledge_point(
    point_id: Annotated[Identifier, Path(alias="id")],
    revision: Annotated[int, Depends(get_resource_revision)],
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> Response:
    await service.delete_knowledge_point(account.token_hash, csrf, point_id, revision)
    return Response(status_code=204, headers={"Cache-Control": "private, no-store"})


@router.patch(
    "/knowledge-points/{id}",
    operation_id="api23",
    response_model=KnowledgeMutationResponse,
    dependencies=[Depends(require_same_origin_json)],
    responses={
        code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 429, 500, 503)
    },
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def update_knowledge_point(
    point_id: Annotated[Identifier, Path(alias="id")],
    payload: KnowledgePatchRequest,
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> KnowledgeMutationResponse:
    result = await service.update_knowledge_point(account.token_hash, csrf, point_id, payload)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.post(
    "/courses/{courseId}/search",
    operation_id="api24",
    response_model=SearchResponse,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 422, 429, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def search_course_sources(
    course_id: Annotated[Identifier, Path(alias="courseId")],
    payload: SearchRequest,
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> SearchResponse:
    result = await service.search(account.token_hash, csrf, course_id, payload)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.get(
    "/sources/{chunkId}",
    operation_id="api25",
    response_model=SourceRef,
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 422, 429, 500, 503)},
)
async def get_source(
    chunk_id: Annotated[Identifier, Path(alias="chunkId")],
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> SourceRef:
    result = await service.source(account.token_hash, chunk_id)
    response.headers["Cache-Control"] = "private, no-store"
    return result


@router.post(
    "/materials/{id}/reprocess",
    operation_id="api39",
    status_code=202,
    response_model=JobReceipt,
    dependencies=[Depends(require_same_origin_json)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def reprocess_material(
    material_id: Annotated[Identifier, Path(alias="id")],
    payload: ReprocessRequest,
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> JobReceipt:
    result = await service.reprocess(account.token_hash, csrf, material_id, payload)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get(
    "/materials/{id}/delete-preview",
    operation_id="api55",
    response_model=DeletePreview,
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 500, 503)},
)
async def preview_material_deletion(
    material_id: Annotated[Identifier, Path(alias="id")],
    response: Response,
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> DeletePreview:
    result = await service.preview_delete(account.token_hash, material_id)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.delete(
    "/materials/{id}",
    operation_id="api56",
    response_model=DeleteResponse,
    dependencies=[Depends(require_same_origin)],
    responses={code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 422, 500, 503)},
    openapi_extra=SESSION_WRITE_HEADERS,
)
async def confirm_material_deletion(
    material_id: Annotated[Identifier, Path(alias="id")],
    response: Response,
    required: Annotated[DeleteHeaders, Depends(get_delete_headers)],
    account: Annotated[AccountSessionRequest, Depends(get_account_session_request)],
    csrf: Annotated[str | None, Depends(get_csrf_header)],
    service: Annotated[MaterialService, Depends(get_material_service)],
) -> DeleteResponse:
    result = await service.confirm_delete(
        account.token_hash, csrf, material_id, required.delete_token, required.idempotency_key
    )
    response.headers["Cache-Control"] = "no-store"
    return result
