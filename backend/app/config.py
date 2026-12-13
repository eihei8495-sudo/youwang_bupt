"""应用全局配置（支持零配置开箱运行，也支持环境变量注入真实大模型 Key）"""

import os
from pathlib import Path

# 项目根目录 e:\雏雁
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = PROJECT_ROOT / "backend" / "youwang.db"

# 可选：大模型 API 配置（兼容 DeepSeek / 通义千问 / OpenAI JSON Mode）
# 未配置时系统自动降级为内置中文语义规则拆解器，不影响任何功能运行
LLM_API_KEY = os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY") or ""
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")

# 动态 .ics 订阅链接中的小程序唤起地址占位（上线后替换为真实 wx URL Link）
MINIPROGRAM_LAUNCH_URL = os.getenv("MINIPROGRAM_LAUNCH_URL", "https://wxaurl.cn/youwang-demo")
API_PUBLIC_BASE = os.getenv("API_PUBLIC_BASE", "http://127.0.0.1:8000")
