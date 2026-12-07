from app.application.ports.courses import CourseListingRepository
from app.application.schemas.api.generated import CourseList


class CourseListingService:
    def __init__(self, courses: CourseListingRepository) -> None:
        self.courses = courses

    async def list_courses(self, token_hash: bytes) -> CourseList:
        courses = await self.courses.list_courses(token_hash)
        return CourseList(items=courses, total=len(courses))
