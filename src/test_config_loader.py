"""
配置加载器单元测试
"""
import os
import tempfile
from pathlib import Path

import pytest
import yaml

# 设置项目根目录为测试fixture
@pytest.fixture
def sample_config():
    return {
        "log_format": {
            "nginx": {
                "pattern": "^(?P<ip>\\S+) \\S+",
                "timestamp_format": "%d/%b/%Y:%H:%M:%S %z"
            },
            "kong": {
                "format": "json"
            }
        },
        "version_detection": {
            "major_version_threshold": 0.8,
            "min_sample_count": 2
        },
        "timeline": {
            "default_window": "day",
            "timezone": "Asia/Shanghai"
        },
        "field_inference": {
            "type_mapping": {
                "string": "string"
            }
        },
        "diff_detection": {
            "change_reasons": {
                "optional_to_required": {
                    "label": "规范强化"
                }
            }
        },
        "cli": {
            "default_format": "text"
        },
        "report": {
            "template": "templates/report.html"
        }
    }


@pytest.fixture
def config_file(sample_config):
    """创建临时配置文件"""
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".yaml",
        delete=False,
        encoding="utf-8"
    ) as f:
        yaml.dump(sample_config, f)
        temp_path = f.name

    yield temp_path

    # 清理
    os.unlink(temp_path)


@pytest.fixture
def config_with_env(config_file):
    """设置环境变量指向配置文件"""
    os.environ["API_ARCHAEOLOGY_CONFIG"] = config_file
    yield config_file
    # 清理环境变量
    if "API_ARCHAEOLOGY_CONFIG" in os.environ:
        del os.environ["API_ARCHAEOLOGY_CONFIG"]


class TestConfigLoader:
    """配置加载器测试类"""

    def test_load_config_from_env(self, config_with_env):
        """测试从环境变量加载配置"""
        # 重置单例状态
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = ConfigLoader()
        assert config.get("log_format.nginx.pattern") == "^(?P<ip>\\S+) \\S+"

    def test_get_nested_value(self, config_with_env):
        """测试嵌套值访问"""
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = ConfigLoader()
        assert config.get("version_detection.major_version_threshold") == 0.8
        assert config.get("timeline.default_window") == "day"

    def test_get_default_value(self, config_with_env):
        """测试默认值"""
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = ConfigLoader()
        assert config.get("nonexistent.key", "default") == "default"
        assert config.get("version_detection.nonexistent", 100) == 100

    def test_get_section(self, config_with_env):
        """测试获取配置节"""
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = ConfigLoader()
        section = config.get_section("version_detection")
        assert section["major_version_threshold"] == 0.8
        assert section["min_sample_count"] == 2

    def test_property_accessors(self, config_with_env):
        """测试属性访问器"""
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = ConfigLoader()
        assert config.log_format["nginx"]["pattern"] == "^(?P<ip>\\S+) \\S+"
        assert config.version_detection["major_version_threshold"] == 0.8
        assert config.timeline["default_window"] == "day"
        assert config.cli["default_format"] == "text"

    def test_as_dict(self, config_with_env):
        """测试返回完整配置字典"""
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = ConfigLoader()
        config_dict = config.as_dict()
        assert isinstance(config_dict, dict)
        assert "log_format" in config_dict
        assert "version_detection" in config_dict

    

class TestConfigLoaderSingleton:
    """单例模式测试"""

    def test_singleton_instance(self, config_with_env):
        """测试单例返回同一实例"""
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config1 = ConfigLoader()
        config2 = ConfigLoader()
        assert config1 is config2

    def test_reload(self, config_with_env):
        """测试重新加载配置"""
        from src.config_loader import ConfigLoader
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = ConfigLoader()
        original_pattern = config.get("log_format.nginx.pattern")

        # 修改配置文件
        with open(os.environ["API_ARCHAEOLOGY_CONFIG"], "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        cfg["log_format"]["nginx"]["pattern"] = "modified_pattern"
        with open(os.environ["API_ARCHAEOLOGY_CONFIG"], "w", encoding="utf-8") as f:
            yaml.dump(cfg, f)

        config.reload()
        assert config.get("log_format.nginx.pattern") == "modified_pattern"


class TestConvenienceFunctions:
    """便捷函数测试"""

    def test_get_config_function(self, config_with_env):
        """测试 get_config 函数"""
        from src.config_loader import ConfigLoader, get_config
        ConfigLoader._instance = None
        ConfigLoader._config = None

        config = get_config()
        assert isinstance(config, ConfigLoader)

    def test_convenience_functions(self, config_with_env):
        """测试便捷函数"""
        from src.config_loader import (
            ConfigLoader,
            get_log_format_config,
            get_version_detection_config,
            get_timeline_config,
            get_cli_config,
        )
        ConfigLoader._instance = None
        ConfigLoader._config = None

        log_format = get_log_format_config()
        assert "nginx" in log_format

        version_config = get_version_detection_config()
        assert version_config["major_version_threshold"] == 0.8

        timeline = get_timeline_config()
        assert timeline["default_window"] == "day"

        cli = get_cli_config()
        assert cli["default_format"] == "text"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])