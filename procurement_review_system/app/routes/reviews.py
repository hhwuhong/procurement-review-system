from flask import Blueprint, flash, g, redirect, render_template, request, send_file, session, url_for

from app.extensions import db
from app.models import ComplianceReviewResult, Project, ReviewBatch, ReviewIssue
from app.services.annotation_service import AnnotationService
from app.services.export_service import ExportService
from app.services.local_document_viewer_service import LocalDocumentViewerService
from app.services.log_service import LogService
from app.services.rectification_service import RectificationService
from app.services.review_service import ReviewService
from app.utils.auth import login_required, role_required
from app.utils.constants import (
    COMPLIANCE_CONCLUSION_HELP,
    COMPLIANCE_CONCLUSION_LABELS,
    COMPLIANCE_CONCLUSIONS,
    RECTIFICATION_STATUSES,
    REVIEW_DIMENSIONS,
    RISK_LEVELS,
    resolve_compliance_conclusion_filter,
)


review_bp = Blueprint("reviews", __name__)


@review_bp.route("/project/<int:project_id>/start", methods=["POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def start_review(project_id):
    project = Project.query.filter_by(id=project_id, is_deleted=False).first_or_404()
    review_type = request.form.get("review_type", "初审")
    source_batch_id = request.form.get("source_batch_id", type=int)
    if review_type == "复审":
        if not source_batch_id:
            flash("发起复审时必须选择关联的原评审批次。", "warning")
            return redirect(url_for("projects.project_detail", project_id=project_id))
        source_batch = db.session.get(ReviewBatch, source_batch_id)
        if not source_batch or source_batch.project_id != project.id:
            flash("所选原评审批次无效，请重新选择。", "warning")
            return redirect(url_for("projects.project_detail", project_id=project_id))
    try:
        batch = ReviewService().start_review(project, session["user_id"], review_type, source_batch_id)
        LogService.record_operation(g.current_user, "发起评审", "智能评审", f"项目 {project.name} 生成批次 {batch.batch_no}")
        flash("评审完成。", "success")
        return redirect(url_for("reviews.batch_detail", batch_id=batch.id))
    except Exception as exc:  # noqa: BLE001
        flash(str(exc), "danger")
        return redirect(url_for("projects.project_detail", project_id=project_id))


@review_bp.route("/batch/<int:batch_id>")
@login_required
def batch_detail(batch_id):
    batch = ReviewBatch.query.get_or_404(batch_id)
    dimension = request.args.get("dimension", "")
    risk_level = request.args.get("risk_level", "")
    query = ReviewIssue.query.filter_by(review_batch_id=batch.id)
    if dimension:
        query = query.filter_by(dimension=dimension)
    if risk_level:
        query = query.filter_by(risk_level=risk_level)
    issues = query.order_by(ReviewIssue.issue_no.asc()).all()
    compare_result = None
    if batch.review_type == "复审" and batch.source_batch:
        from app.services.comparison_service import compare_reviews

        compare_result = compare_reviews(batch.source_batch, batch)
    return render_template(
        "reviews/detail.html",
        batch=batch,
        issues=issues,
        dimensions=REVIEW_DIMENSIONS,
        risk_levels=RISK_LEVELS,
        selected_dimension=dimension,
        selected_risk=risk_level,
        compare_result=compare_result,
        rectification_statuses=RECTIFICATION_STATUSES,
        compliance_conclusions=COMPLIANCE_CONCLUSIONS,
    )


@review_bp.route("/issues/<int:issue_id>", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser", "finance_reviewer", "legal_reviewer", "audit_reviewer")
def issue_detail(issue_id):
    issue = ReviewIssue.query.get_or_404(issue_id)
    if request.method == "POST":
        try:
            RectificationService.submit_issue_rectification(
                issue,
                request.form.get("status", ""),
                request.form.get("description", ""),
                session["user_id"],
            )
            db.session.commit()
            LogService.record_operation(g.current_user, "整改反馈", "整改管理", f"提交问题 {issue.issue_no} 整改说明")
            flash("整改反馈已提交。", "success")
            return redirect(url_for("reviews.issue_detail", issue_id=issue.id))
        except Exception as exc:  # noqa: BLE001
            flash(str(exc), "danger")
    return render_template("rectifications/issue_detail.html", issue=issue, statuses=RECTIFICATION_STATUSES)


@review_bp.route("/batch/<int:batch_id>/rectify", methods=["GET", "POST"])
@login_required
@role_required("admin", "purchase_admin", "purchaser")
def batch_rectify(batch_id):
    batch = ReviewBatch.query.get_or_404(batch_id)
    if request.method == "POST":
        submitted_count = 0
        for issue in batch.issues:
            status = request.form.get(f"status_{issue.id}", "").strip()
            description = request.form.get(f"description_{issue.id}", "").strip()
            if status and description:
                try:
                    RectificationService.submit_issue_rectification(issue, status, description, session["user_id"])
                    submitted_count += 1
                except ValueError:
                    continue
        if submitted_count:
            db.session.commit()
        flash("批量整改结果已提交。", "success")
        return redirect(url_for("reviews.batch_detail", batch_id=batch.id))
    return render_template("rectifications/batch.html", batch=batch, statuses=RECTIFICATION_STATUSES)


@review_bp.route("/batch/<int:batch_id>/export")
@login_required
def export_batch(batch_id):
    batch = ReviewBatch.query.get_or_404(batch_id)
    output = ExportService.export_issues_to_excel(batch.project, batch)
    return send_file(
        output,
        as_attachment=True,
        download_name=f"{batch.batch_no}_问题清单.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@review_bp.route("/batch/<int:batch_id>/document")
@login_required
def batch_document_view(batch_id):
    batch = ReviewBatch.query.get_or_404(batch_id)
    file_record = batch.project_file
    ReviewService().ensure_parsed(file_record)
    preview = ReviewService.preview_parsed_document(file_record)
    if not preview:
        flash("该批次关联文件尚未解析。", "warning")
        return redirect(url_for("reviews.batch_detail", batch_id=batch.id))

    highlight_view = AnnotationService.build_highlight_view(file_record.parsed_document, batch.issues)
    local_view_result = None
    if request.args.get("open_local", "1") != "0":
        local_docx = LocalDocumentViewerService.build_highlight_docx(
            file_record,
            file_record.parsed_document,
            batch.issues,
            title="评审高亮文本",
        )
        local_view_result = LocalDocumentViewerService.open_preferred(local_docx)
    related_batches = (
        ReviewBatch.query.filter_by(project_id=batch.project_id)
        .order_by(ReviewBatch.created_at.desc())
        .all()
    )
    return render_template(
        "reviews/document_view.html",
        batch=batch,
        file_record=file_record,
        preview=preview,
        highlight_view=highlight_view,
        local_view_result=local_view_result,
        related_batches=related_batches,
    )


@review_bp.route("/batch/<int:batch_id>/compliance")
@login_required
def batch_compliance_results(batch_id):
    batch = ReviewBatch.query.get_or_404(batch_id)
    dimension = request.args.get("dimension", "").strip()
    conclusion = request.args.get("conclusion", "").strip()
    risk_level = request.args.get("risk_level", "").strip()

    query = ComplianceReviewResult.query.filter_by(review_batch_id=batch.id)
    if dimension:
        query = query.filter_by(dimension=dimension)
    if conclusion:
        query = query.filter(ComplianceReviewResult.conclusion.in_(resolve_compliance_conclusion_filter(conclusion)))
    if risk_level:
        query = query.filter_by(risk_level=risk_level)
    results = query.order_by(ComplianceReviewResult.point_code.asc()).all()
    return render_template(
        "reviews/compliance_results.html",
        batch=batch,
        results=results,
        dimensions=["财务", "审计", "法规"],
        risk_levels=RISK_LEVELS,
        conclusions=COMPLIANCE_CONCLUSIONS,
        conclusion_labels=COMPLIANCE_CONCLUSION_LABELS,
        conclusion_help=COMPLIANCE_CONCLUSION_HELP,
        selected_dimension=dimension,
        selected_conclusion=conclusion,
        selected_risk=risk_level,
    )


@review_bp.route("/batch/<int:batch_id>/compliance/export")
@login_required
def export_compliance_results(batch_id):
    batch = ReviewBatch.query.get_or_404(batch_id)
    output = ExportService.export_compliance_results_to_excel(batch.project, batch)
    return send_file(
        output,
        as_attachment=True,
        download_name=f"{batch.batch_no}_合规点审查结果.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@review_bp.route("/batch/<int:batch_id>/report")
@login_required
def batch_report(batch_id):
    batch = ReviewBatch.query.get_or_404(batch_id)
    risk_stats = {
        "高": sum(1 for issue in batch.issues if issue.risk_level == "高"),
        "中": sum(1 for issue in batch.issues if issue.risk_level == "中"),
        "低": sum(1 for issue in batch.issues if issue.risk_level == "低"),
    }
    rectification_stats = {
        "已反馈": sum(1 for issue in batch.issues if issue.rectifications),
        "未反馈": sum(1 for issue in batch.issues if not issue.rectifications),
    }
    return render_template(
        "reviews/report.html",
        batch=batch,
        risk_stats=risk_stats,
        rectification_stats=rectification_stats,
    )
