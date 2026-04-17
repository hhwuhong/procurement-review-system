from app.extensions import db
from app.models import Rectification, ReviewIssue


class RectificationService:
    @staticmethod
    def submit_issue_rectification(issue: ReviewIssue, status: str, description: str, user_id: int):
        if status == "不采纳" and not description.strip():
            raise ValueError("选择“不采纳”时必须填写原因。")
        rectification = Rectification(
            issue_id=issue.id,
            status=status,
            description=description.strip(),
            submitted_by=user_id,
        )
        db.session.add(rectification)
        db.session.commit()
        return rectification
