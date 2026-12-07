from app.application.errors import ContractError
from app.application.ports.courses import CourseDetailRepository
from app.application.schemas.api.generated import Course


class CourseDetailService:
    def __init__(self, courses: CourseDetailRepository) -> None:
        self.courses = courses

    async def get_course(self, token_hash: bytes, course_id: str) -> Course:
        course = await self.courses.get_course(token_hash, course_id)
        if course is None:
            raise ContractError("NOT_FOUND", "课程不存在。")
        return course
