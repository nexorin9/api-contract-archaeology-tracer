"""
配置加载器模块
负责加载和解析 config.yaml 配置文件
"""
import os
from pathlib import Path
from typing import Any, Dict, Optional

import yaml


class ConfigLoader:
    """配置加载器"""

    _instance: Optional["ConfigLoader"] = None
    _config: Optional[Dict[str, Any]] = None

    def __new__(cls) -> "ConfigLoader":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._config is None:
            self._load_config()

    def _find_config_file(self) -> Path:
        """查找配置文件路径"""
        # 首先检查环境变量
        env_path = os.environ.get("API_ARCHAEOLOGY_CONFIG")
        if env_path:
            return Path(env_path)

        # 检查项目根目录
        project_root = Path(__file__).parent.parent
        config_path = project_root / "config.yaml"
        if config_path.exists():
            return config_path

        # 检查当前目录
        cwd_config = Path.cwd() / "config.yaml"
        if cwd_config.exists():
            return cwd_config

        # 抛出异常
        raise FileNotFoundError(
            "config.yaml not found. Please ensure config.yaml exists in the project root directory."
        )

    def _load_config(self) -> None:
        """加载配置文件"""
        config_path = self._find_config_file()
        with open(config_path, "r", encoding="utf-8") as f:
            self._config = yaml.safe_load(f)

    def reload(self) -> None:
        """重新加载配置"""
        self._config = None
        self._load_config()

    def get(self, key: str, default: Any = None) -> Any:
        """
        获取配置值，支持点号路径访问

        例如:
            config.get("log_format.nginx.pattern")
            config.get("version_detection.major_version_threshold")
        """
        if self._config is None:
            self._load_config()

        keys = key.split(".")
        value = self._config

        for k in keys:
            if isinstance(value, dict):
                value = value.get(k)
                if value is None:
                    return default
            else:
                return default

        return value if value is not None else default

    def get_section(self, section: str) -> Dict[str, Any]:
        """获取配置节"""
        if self._config is None:
            self._load_config()
        return self._config.get(section, {})

    @property
    def log_format(self) -> Dict[str, Any]:
        """获取日志格式配置"""
        return self.get_section("log_format")

    @property
    def version_detection(self) -> Dict[str, Any]:
        """获取版本检测配置"""
        return self.get_section("version_detection")

    @property
    def timeline(self) -> Dict[str, Any]:
        """获取时间线配置"""
        return self.get_section("timeline")

    @property
    def field_inference(self) -> Dict[str, Any]:
        """获取字段推断配置"""
        return self.get_section("field_inference")

    @property
    def diff_detection(self) -> Dict[str, Any]:
        """获取差异检测配置"""
        return self.get_section("diff_detection")

    @property
    def cli(self) -> Dict[str, Any]:
        """获取 CLI 配置"""
        return self.get_section("cli")

    @property
    def report(self) -> Dict[str, Any]:
        """获取报告配置"""
        return self.get_section("report")

    def as_dict(self) -> Dict[str, Any]:
        """返回完整配置字典"""
        if self._config is None:
            self._load_config()
        return self._config.copy()


def get_config() -> ConfigLoader:
    """获取配置加载器单例"""
    return ConfigLoader()


# 便捷函数
def get_log_format_config() -> Dict[str, Any]:
    """获取日志格式配置"""
    return get_config().log_format


def get_version_detection_config() -> Dict[str, Any]:
    """获取版本检测配置"""
    return get_config().version_detection


def get_timeline_config() -> Dict[str, Any]:
    """获取时间线配置"""
    return get_config().timeline


def get_field_inference_config() -> Dict[str, Any]:
    """获取字段推断配置"""
    return get_config().field_inference


def get_diff_detection_config() -> Dict[str, Any]:
    """获取差异检测配置"""
    return get_config().diff_detection


def get_cli_config() -> Dict[str, Any]:
    """获取 CLI 配置"""
    return get_config().cli


def get_report_config() -> Dict[str, Any]:
    """获取报告配置"""
    return get_config().report