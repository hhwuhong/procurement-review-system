import uuid
from pathlib import Path

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import AiPreReview, Project, ProjectFile, ReviewBatch


class FileService:
    MAIN_FILE_DELETE_MESSAGE = "主采购文件不可删除"
    CURRENT_MAIN_FILE_DELETE_MESSAGE = "当前版本主采购文件不可删除"
    REFERENCED_FILE_DELETE_MESSAGE = "当前文件已被评审流程引用，不可删除"

    @staticmethod
    def allowed_file(filename: str) -> bool:
        return "." in filename and filename.rsplit(".", 1)[1].lower() in current_app.config["ALLOWED_EXTENSIONS"]

    @staticmethod
    def save_project_file(project: Project, upload_file: FileStorage, file_type: str, uploaded_by: int, remark: str = ""):
        if not upload_file or not upload_file.filename:
            raise ValueError("请选择要上传的文件。")
        if not FileService.allowed_file(upload_file.filename):
            raise ValueError("文件类型不支持，仅允许 doc/docx/pdf/txt/xlsx。")

        original_name = upload_file.filename
        ext = original_name.rsplit(".", 1)[1].lower()
        safe_name = secure_filename(original_name)
        stored_name = f"{uuid.uuid4().hex}_{safe_name}"
        project_dir = Path(current_app.config["UPLOAD_DIR"]) / str(project.id)
        project_dir.mkdir(parents=True, exist_ok=True)
        storage_path = project_dir / stored_name
        upload_file.save(storage_path)

        version_no = 1
        if file_type in {"main", "revision"}:
            current_main = (
                ProjectFile.query.filter_by(project_id=project.id, is_current=True, is_deleted=False)
                .filter(ProjectFile.file_type.in_(["main", "revision"]))
                .all()
            )
            if current_main:
                version_no = max(item.version_no for item in current_main) + 1
                for item in current_main:
                    item.is_current = False

        file_record = ProjectFile(
            project_id=project.id,
            file_name=stored_name,
            original_filename=original_name,
            file_type=file_type,
            file_ext=ext,
            file_path=str(storage_path),
            version_no=version_no,
            is_current=file_type in {"main", "revision"},
            uploaded_by=uploaded_by,
            remark=remark,
        )
        db.session.add(file_record)
        db.session.commit()
        return file_record

    @staticmethod
    def get_current_main_file(project_id: int):
        return (
            ProjectFile.query.filter_by(project_id=project_id, is_current=True, is_deleted=False)
            .filter(ProjectFile.file_type.in_(["main", "revision"]))
            .first()
        )

    @staticmethod
    def is_main_procurement_file(file_record: ProjectFile) -> bool:
        return file_record.file_type in {"main", "revision"}

    @staticmethod
    def is_current_active_file(file_record: ProjectFile) -> bool:
        return bool(file_record.is_current and FileService.is_main_procurement_file(file_record))

    @staticmethod
    def can_delete_file(file_record: ProjectFile) -> tuple[bool, str]:
        if FileService.is_main_procurement_file(file_record):
            if FileService.is_current_active_file(file_record):
                return False, FileService.CURRENT_MAIN_FILE_DELETE_MESSAGE
            return False, FileService.MAIN_FILE_DELETE_MESSAGE

        has_review_batch = ReviewBatch.query.filter_by(project_file_id=file_record.id).first() is not None
        has_pre_review = AiPreReview.query.filter_by(file_id=file_record.id).first() is not None
        if file_record.parsed_document or has_review_batch or has_pre_review:
            return False, FileService.REFERENCED_FILE_DELETE_MESSAGE
        return True, ""

    @staticmethod
    def logical_delete(file_record: ProjectFile):
        allowed, message = FileService.can_delete_file(file_record)
        if not allowed:
            raise ValueError(message)
        file_record.is_deleted = True
        db.session.commit()
