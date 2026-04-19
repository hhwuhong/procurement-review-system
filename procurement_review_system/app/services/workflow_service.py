from __future__ import annotations

from datetime import datetime
from typing import Optional, Union

from app.extensions import db
from app.models import AiPreReviewItem, Project, ReviewAssignment, ReviewRecord, User, WorkflowLog
from app.utils.constants import (
    AUDIT_CONFIRM_CONCLUSIONS,
    REVIEW_CONCLUSIONS,
    REVIEW_ROLE_ORDER,
    REVIEW_ROLE_TO_DIMENSION,
    WORKFLOW_NODE_LABELS,
    WORKFLOW_STATUS_LABELS,
)


class WorkflowService:
    @staticmethod
    def initialize_project(project: Project, user: User, remarks: str = ""):
        status = project.current_status or "draft"
        project.status = WORKFLOW_STATUS_LABELS.get(status, "草稿")
        project.current_node = WORKFLOW_NODE_LABELS.get(status, "采购员")
        WorkflowService._add_log(project, None, status, "创建项目", user, remarks)
        db.session.commit()
        return project

    @staticmethod
    def submit_for_assignment(project: Project, user: User, remarks: str = ""):
        if project.current_status not in {"pending_review", "draft", "ai_pre_review_failed"}:
            raise ValueError("当前状态下不能提交 AI 预审。")
        WorkflowService._transition(project, "ai_pre_reviewing", "触发AI预审", user, remarks)
        return project

    @staticmethod
    def start_ai_pre_review(project: Project, user_id: Union[int, User], remarks: str = ""):
        user = user_id if isinstance(user_id, User) else User.query.get(user_id)
        if project.current_status not in {"pending_review", "draft", "ai_pre_review_failed"}:
            raise ValueError("当前状态下不能执行 AI 初步评审。")
        WorkflowService._transition(project, "ai_pre_reviewing", "触发AI预审", user, remarks)
        return project

    @staticmethod
    def complete_ai_pre_review(project: Project, user_id: Union[int, User], remarks: str = ""):
        user = user_id if isinstance(user_id, User) else User.query.get(user_id)
        WorkflowService._transition(project, "pending_assignment", "AI预审完成", user, remarks, auto_commit=False)
        return project

    @staticmethod
    def fail_ai_pre_review(project: Project, user_id: Union[int, User], remarks: str = ""):
        user = user_id if isinstance(user_id, User) else User.query.get(user_id)
        WorkflowService._transition(project, "ai_pre_review_failed", "AI预审失败", user, remarks, auto_commit=False)
        return project

    @staticmethod
    def assign_reviewers(project: Project, admin_user: User, reviewers: dict, remarks: str = ""):
        if project.current_status != "pending_assignment":
            raise ValueError("仅 AI 预审完成后的项目可分派。")
        if not reviewers.get("finance_reviewer") or not reviewers.get("legal_reviewer") or not reviewers.get("audit_reviewer"):
            raise ValueError("财务、法规、审计评审员都必须指派到具体用户。")

        latest_pre_review = (
            project.ai_pre_reviews and sorted(project.ai_pre_reviews, key=lambda item: (item.created_at, item.id), reverse=True)[0]
        )
        if not latest_pre_review or latest_pre_review.status != "成功":
            raise ValueError("请先完成 AI 初步评审，再进行分派。")

        for role_name, reviewer in reviewers.items():
            assignment = ReviewAssignment.query.filter_by(project_id=project.id, review_role=role_name).first()
            if not assignment:
                assignment = ReviewAssignment(project_id=project.id, review_role=role_name)
            assignment.ai_pre_review_id = latest_pre_review.id
            assignment.reviewer_id = reviewer.id
            assignment.reviewer_name = reviewer.full_name
            assignment.assigned_by = admin_user.id
            assignment.status = "待处理"
            assignment.remarks = remarks
            assignment.assigned_at = datetime.utcnow()
            assignment.completed_at = None
            db.session.add(assignment)

        WorkflowService._transition(project, "finance_reviewing", "分派评审员", admin_user, remarks, auto_commit=False)
        db.session.commit()
        return project

    @staticmethod
    def submit_review(
        project: Project,
        reviewer: User,
        review_role: str,
        form_data,
    ):
        conclusion = form_data.get("conclusion", "")
        if conclusion not in REVIEW_CONCLUSIONS:
            raise ValueError("评审结论不合法。")
        assignment = ReviewAssignment.query.filter_by(
            project_id=project.id,
            review_role=review_role,
            reviewer_id=reviewer.id,
        ).first()
        if not assignment:
            raise ValueError("当前项目未分派给您进行该类评审。")

        summary_record = ReviewRecord(
            project_id=project.id,
            assignment_id=assignment.id,
            reviewer_id=reviewer.id,
            review_role=review_role,
            record_type="review",
            conclusion=conclusion,
            review_dimension=REVIEW_ROLE_TO_DIMENSION.get(review_role, ""),
            reviewer_decision="确认",
            reviewer_problem=form_data.get("problem_description", "").strip(),
            reviewer_suggestion=form_data.get("suggestion", "").strip(),
            reviewer_comment=form_data.get("reviewer_comment", "").strip(),
            final_risk_level=form_data.get("final_risk_level", "").strip() or None,
            problem_description=form_data.get("problem_description", "").strip(),
            suggestion=form_data.get("suggestion", "").strip(),
            attachment_remark=form_data.get("attachment_remark", "").strip(),
            ai_summary=form_data.get("ai_summary", "").strip(),
            confirmed_at=datetime.utcnow(),
        )
        db.session.add(summary_record)

        pre_review_id = form_data.get("pre_review_id", type=int)
        if pre_review_id:
            ai_items = AiPreReviewItem.query.filter_by(pre_review_id=pre_review_id, dimension=REVIEW_ROLE_TO_DIMENSION.get(review_role, "")).all()
            for item in ai_items:
                decision = form_data.get(f"ai_item_{item.id}_decision", "").strip()
                if decision not in {"确认", "修改", "驳回"}:
                    continue
                db.session.add(
                    ReviewRecord(
                        project_id=project.id,
                        assignment_id=assignment.id,
                        ai_item_id=item.id,
                        reviewer_id=reviewer.id,
                        review_role=review_role,
                        review_dimension=item.dimension,
                        record_type="review_item",
                        conclusion=decision,
                        reviewer_decision=decision,
                        reviewer_problem=form_data.get(f"ai_item_{item.id}_problem", "").strip(),
                        reviewer_basis=form_data.get(f"ai_item_{item.id}_basis", "").strip(),
                        reviewer_suggestion=form_data.get(f"ai_item_{item.id}_suggestion", "").strip(),
                        reviewer_required_fix=form_data.get(f"ai_item_{item.id}_required_fix") == "on",
                        reviewer_comment=form_data.get(f"ai_item_{item.id}_comment", "").strip(),
                        final_risk_level=form_data.get(f"ai_item_{item.id}_risk_level", "").strip() or item.risk_level,
                        is_false_positive=decision == "驳回",
                        is_new_issue=False,
                        problem_description=form_data.get(f"ai_item_{item.id}_problem", "").strip() or item.problem,
                        suggestion=form_data.get(f"ai_item_{item.id}_suggestion", "").strip() or item.suggestion,
                        confirmed_at=datetime.utcnow(),
                    )
                )

        new_issue_problem = form_data.get("new_issue_problem", "").strip()
        if new_issue_problem:
            db.session.add(
                ReviewRecord(
                    project_id=project.id,
                    assignment_id=assignment.id,
                    reviewer_id=reviewer.id,
                    review_role=review_role,
                    review_dimension=REVIEW_ROLE_TO_DIMENSION.get(review_role, ""),
                    record_type="review_item",
                    conclusion="新增",
                    reviewer_decision="新增",
                    reviewer_problem=new_issue_problem,
                    reviewer_basis=form_data.get("new_issue_basis", "").strip(),
                    reviewer_suggestion=form_data.get("new_issue_suggestion", "").strip(),
                    reviewer_required_fix=form_data.get("new_issue_required_fix") == "on",
                    reviewer_comment=form_data.get("new_issue_comment", "").strip(),
                    final_risk_level=form_data.get("new_issue_risk_level", "").strip() or "中",
                    is_false_positive=False,
                    is_new_issue=True,
                    problem_description=new_issue_problem,
                    suggestion=form_data.get("new_issue_suggestion", "").strip(),
                    confirmed_at=datetime.utcnow(),
                )
            )
        assignment.status = "已完成"
        assignment.completed_at = datetime.utcnow()
        WorkflowService._refresh_after_reviews(project, reviewer, f"{REVIEW_ROLE_TO_DIMENSION.get(review_role, review_role)}评审提交")
        db.session.commit()
        return summary_record

    @staticmethod
    def submit_revision(project: Project, purchaser: User, remarks: str = ""):
        if project.created_by != purchaser.id and not purchaser.has_role("admin"):
            raise ValueError("仅项目发起采购员可提交修改完成。")
        if project.current_status not in {"waiting_revision", "rejected"}:
            raise ValueError("当前项目不处于待修改状态。")
        WorkflowService._transition(project, "waiting_audit_confirm", "采购员提交修改", purchaser, remarks)
        db.session.commit()
        return project

    @staticmethod
    def submit_audit_confirmation(project: Project, auditor: User, conclusion: str, remarks: str = ""):
        if project.current_status != "waiting_audit_confirm":
            raise ValueError("当前项目不处于待审计确认状态。")
        if conclusion not in AUDIT_CONFIRM_CONCLUSIONS:
            raise ValueError("审计确认结论不合法。")
        assignment = ReviewAssignment.query.filter_by(
            project_id=project.id,
            review_role="audit_reviewer",
            reviewer_id=auditor.id,
        ).first()
        if not assignment:
            raise ValueError("当前项目未分派给您进行审计确认。")

        record = ReviewRecord(
            project_id=project.id,
            assignment_id=assignment.id,
            reviewer_id=auditor.id,
            review_role="audit_reviewer",
            record_type="audit_confirm",
            conclusion=conclusion,
            problem_description=remarks.strip(),
            suggestion="",
            attachment_remark="",
        )
        db.session.add(record)
        next_status = "waiting_admin_confirm" if conclusion == "同意" else "waiting_revision"
        action = "审计确认同意" if conclusion == "同意" else "审计确认退回"
        WorkflowService._transition(project, next_status, action, auditor, remarks, auto_commit=False)
        db.session.commit()
        return record

    @staticmethod
    def final_confirm(project: Project, admin_user: User, remarks: str = ""):
        if project.current_status != "waiting_admin_confirm":
            raise ValueError("当前项目不处于待采购管理员确认状态。")
        WorkflowService._transition(project, "completed", "采购管理员最终确认", admin_user, remarks)
        return project

    @staticmethod
    def get_user_todos(user: User):
        data = {"primary": [], "secondary": []}
        if user.has_role("admin") or user.has_role("purchase_admin"):
            data["primary"] = Project.query.filter(
                Project.is_deleted.is_(False),
                Project.current_status.in_(["pending_review", "ai_pre_review_failed", "pending_assignment"])
            ).order_by(Project.project_date.desc(), Project.created_at.desc()).all()
            data["secondary"] = Project.query.filter_by(current_status="waiting_admin_confirm", is_deleted=False).order_by(
                Project.project_date.desc(),
                Project.created_at.desc(),
            ).all()
            return data

        if user.has_role("purchaser"):
            data["primary"] = Project.query.filter_by(created_by=user.id, current_status="waiting_revision", is_deleted=False).order_by(
                Project.project_date.desc(),
                Project.created_at.desc(),
            ).all()
            data["secondary"] = Project.query.filter_by(created_by=user.id, is_deleted=False).order_by(
                Project.project_date.desc(),
                Project.created_at.desc(),
            ).limit(20).all()
            return data

        if user.has_role("finance_reviewer"):
            role = "finance_reviewer"
        elif user.has_role("legal_reviewer"):
            role = "legal_reviewer"
        else:
            role = "audit_reviewer"

        primary = (
            Project.query.join(ReviewAssignment)
            .filter(
                Project.is_deleted.is_(False),
                ReviewAssignment.reviewer_id == user.id,
                ReviewAssignment.review_role == role,
                ReviewAssignment.status == "待处理",
            )
            .order_by(Project.project_date.desc(), Project.created_at.desc())
            .all()
        )
        data["primary"] = primary
        if role == "audit_reviewer":
            data["secondary"] = (
                Project.query.join(ReviewAssignment)
                .filter(
                    Project.is_deleted.is_(False),
                    ReviewAssignment.reviewer_id == user.id,
                    ReviewAssignment.review_role == "audit_reviewer",
                    Project.current_status == "waiting_audit_confirm",
                )
                .order_by(Project.project_date.desc(), Project.created_at.desc())
                .all()
            )
        return data

    @staticmethod
    def _refresh_after_reviews(project: Project, user: User, action: str):
        assignments = {item.review_role: item for item in project.review_assignments}
        if not all(role in assignments for role in REVIEW_ROLE_ORDER):
            WorkflowService._transition(project, "pending_assignment", action, user, auto_commit=False)
            return

        first_pending = next((role for role in REVIEW_ROLE_ORDER if assignments[role].status != "已完成"), None)
        if first_pending:
            status = {
                "finance_reviewer": "finance_reviewing",
                "legal_reviewer": "legal_reviewing",
                "audit_reviewer": "audit_reviewing",
            }[first_pending]
            WorkflowService._transition(project, status, action, user, auto_commit=False)
            return

        review_records = ReviewRecord.query.filter_by(project_id=project.id, record_type="review").all()
        need_revision = any(record.conclusion in {"修改后通过", "退回修改"} for record in review_records)
        if need_revision:
            WorkflowService._transition(project, "waiting_revision", action, user, auto_commit=False)
        else:
            WorkflowService._transition(project, "waiting_admin_confirm", action, user, auto_commit=False)

    @staticmethod
    def _transition(project: Project, to_status: str, action: str, user: User, remarks: str = "", auto_commit: bool = True):
        from_status = project.current_status
        project.current_status = to_status
        project.current_node = WORKFLOW_NODE_LABELS.get(to_status, "采购员")
        project.status = WORKFLOW_STATUS_LABELS.get(to_status, to_status)
        WorkflowService._add_log(project, from_status, to_status, action, user, remarks)
        if auto_commit:
            db.session.commit()

    @staticmethod
    def _add_log(project: Project, from_status: Optional[str], to_status: str, action: str, user: User, remarks: str = ""):
        db.session.add(
            WorkflowLog(
                project_id=project.id,
                from_status=from_status,
                to_status=to_status,
                action=action,
                operator_id=getattr(user, "id", None),
                operator_name=getattr(user, "full_name", None) or getattr(user, "username", None),
                remarks=remarks.strip(),
            )
        )
