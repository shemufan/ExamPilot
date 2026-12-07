from datetime import UTC, datetime

from app.application.errors import ContractError
from app.application.ports.courses import CourseDeletePreviewRepository
from app.application.schemas.api.generated import DeleteCounts, DeletePreview
from app.domain.delete_previews import DELETE_PREVIEW_TTL, DeletePreviewClaims, DeletePreviewSigner


class CourseDeletePreviewService:
    def __init__(
        self, courses: CourseDeletePreviewRepository, signer: DeletePreviewSigner | None
    ) -> None:
        self.courses = courses
        self.signer = signer

    async def preview(self, token_hash: bytes, course_id: str) -> DeletePreview:
        snapshot = await self.courses.get_delete_preview(token_hash, course_id)
        if snapshot is None:
            raise ContractError("NOT_FOUND", "课程不存在。")
        if self.signer is None:
            raise ContractError("SERVICE_UNAVAILABLE", "课程删除预览尚未配置。")

        impact = snapshot.impact
        expires_at = datetime.now(UTC).replace(microsecond=0) + DELETE_PREVIEW_TTL
        claims = DeletePreviewClaims(
            user_id=snapshot.user_id,
            resource_type="course",
            resource_id=snapshot.course_id,
            revision=snapshot.revision,
            impact_hash=impact.fingerprint(),
            expires_at=expires_at,
        )
        return DeletePreview(
            resource_type=claims.resource_type,
            resource_id=claims.resource_id,
            delete_token=self.signer.sign(claims),
            expires_at=expires_at,
            counts=DeleteCounts(
                materials=len(impact.material_ids),
                knowledge_points=len(impact.knowledge_point_ids),
                assessments=len(impact.assessment_ids),
                submissions=len(impact.submission_ids),
                affected_tasks=len(impact.affected_task_keys),
            ),
            affected_task_keys=sorted(impact.affected_task_keys),
            warnings=[],
        )
