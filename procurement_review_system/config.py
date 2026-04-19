import configparser
from pathlib import Path
from typing import Optional


class ConfigLoader:
    """从 ini 文件读取系统配置。"""

    REQUIRED_SECTIONS = ["app", "database", "upload", "logging", "jdy"]

    def __init__(self, config_path: Optional[str] = None):
        root = Path(__file__).resolve().parent
        self.root_path = root
        self.config_path = Path(config_path) if config_path else root / "config.ini"
        if not self.config_path.exists():
            raise FileNotFoundError(
                f"未找到配置文件：{self.config_path}。请先复制 config.example.ini 为 config.ini 并完成配置。"
            )
        self.parser = configparser.ConfigParser()
        self.parser.read(self.config_path, encoding="utf-8")
        self._validate_sections()

    def _validate_sections(self):
        missing = [section for section in self.REQUIRED_SECTIONS if section not in self.parser]
        if missing:
            raise ValueError(f"配置文件缺少必要节点：{', '.join(missing)}")

    def get(self, section: str, option: str, fallback=None):
        return self.parser.get(section, option, fallback=fallback)

    def getint(self, section: str, option: str, fallback=None):
        return self.parser.getint(section, option, fallback=fallback)

    def getfloat(self, section: str, option: str, fallback=None):
        return self.parser.getfloat(section, option, fallback=fallback)

    def getboolean(self, section: str, option: str, fallback=None):
        return self.parser.getboolean(section, option, fallback=fallback)

    def as_flask_config(self) -> dict:
        app_name = self.get("app", "name", fallback="采购文件智能评审系统")
        upload_dir = self.root_path / self.get("upload", "upload_dir", fallback="uploads")
        log_dir = self.root_path / self.get("logging", "log_dir", fallback="logs")
        instance_dir = self.root_path / self.get("app", "instance_dir", fallback="instance")
        upload_dir.mkdir(parents=True, exist_ok=True)
        log_dir.mkdir(parents=True, exist_ok=True)
        instance_dir.mkdir(parents=True, exist_ok=True)

        db_uri = self.get("database", "uri", fallback="")
        if not db_uri:
            sqlite_path = instance_dir / "procurement_review.db"
            db_uri = f"sqlite:///{sqlite_path}"
        else:
            db_uri = self._normalize_database_uri(db_uri, instance_dir)

        return {
            "APP_NAME": app_name,
            "SECRET_KEY": self.get("app", "secret_key", fallback="change-me"),
            "DEBUG": self.getboolean("app", "debug", fallback=False),
            "INSTANCE_DIR": str(instance_dir),
            "SQLALCHEMY_DATABASE_URI": db_uri,
            "SQLALCHEMY_TRACK_MODIFICATIONS": False,
            "MAX_CONTENT_LENGTH": self.getint("upload", "max_content_length", fallback=20) * 1024 * 1024,
            "UPLOAD_DIR": str(upload_dir),
            "ALLOWED_EXTENSIONS": {
                item.strip().lower()
                for item in self.get("upload", "allowed_extensions", fallback="doc,docx,pdf,txt,xlsx").split(",")
                if item.strip()
            },
            "TEXT_PREVIEW_LENGTH": self.getint("upload", "text_preview_length", fallback=3000),
            "DOCUMENT_MAX_TEXT_LENGTH": self.getint("upload", "document_max_text_length", fallback=15000),
            "AI_PRE_REVIEW_AUTO": self.getboolean("app", "ai_pre_review_auto", fallback=False),
            "JDY_ENABLED": self.getboolean("jdy", "enabled", fallback=False),
            "JDY_APP_ID": self.get("jdy", "app_id", fallback=""),
            "JDY_ENTRY_ID": self.get("jdy", "entry_id", fallback=""),
            "JDY_API_KEY": self.get("jdy", "api_key", fallback=""),
            "JDY_API_SECRET": self.get("jdy", "api_secret", fallback=""),
            "JDY_BASE_URL": self.get("jdy", "base_url", fallback=""),
            "LOG_LEVEL": self.get("logging", "level", fallback="INFO"),
            "LOG_DIR": str(log_dir),
            "CONFIG_LOADER": self,
        }

    def _normalize_database_uri(self, db_uri: str, instance_dir: Path) -> str:
        if not db_uri.startswith("sqlite:///"):
            return db_uri

        sqlite_target = db_uri.replace("sqlite:///", "", 1)
        sqlite_path = Path(sqlite_target)
        if not sqlite_path.is_absolute():
            if sqlite_target.startswith("instance/"):
                sqlite_path = self.root_path / sqlite_path
            else:
                sqlite_path = instance_dir / sqlite_path
        sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{sqlite_path}"
