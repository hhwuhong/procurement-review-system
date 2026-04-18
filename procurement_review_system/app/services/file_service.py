import os
import uuid
from pathlib import Path

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Project, ProjectFile


class FileService:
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
        if file_type == "revision":
            project.status = "待复审"
        elif file_type == "main" and project.status == "草稿":
            project.status = "待评审"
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
    def logical_delete(file_record: ProjectFile):
        if os.path.exists(file_record.file_path):
            file_record.is_deleted = True
            db.session.commit()
