# 邮往直前 (YouWang: Campus Time-Gap Task Recommender)

> 北京邮电大学 2026–2027 大学生雏雁计划项目代码雏形  
> 基于“时间—空间—任务”三元匹配的校园碎片时段智能推荐系统

## 一、 项目目录结构

```text
e:\雏雁\
├── docs/                           # 产品设计说明书 (PRD) 与系统架构/算法文档
├── data/                           # 北邮双校区三维路网数据 & 52 条预存任务库
│   ├── campus_bupt_shahe.json      # 沙河校区楼宇、POI、步行矩阵与潮汐基线
│   ├── campus_bupt_benbu.json      # 西土城本部（含教三楼高楼层电梯高峰惩罚）
│   └── preset_tasks_50.json        # 52 条北邮校园“15分钟微任务”预存库
├── backend/                        # Python FastAPI 后端 + SQLite + 三元匹配引擎 + .ics 日历流
├── miniprogram/                    # 微信小程序前端（直接导入微信开发者工具即可运行）
└── simulation/                     # 500 名北邮虚拟学生蒙特卡洛仿真评估与出图脚本
```

## 二、 运行前需要的软件

1. **微信开发者工具**（必须，用于直接打开并预览小程序）：前往微信官方文档下载最新稳定版。
2. **Python 3.10+**（当前本机已安装 `Python 3.11.7`，用于运行后端实时引擎与仿真实验）。
3. **可选（非必需）**：DeepSeek / 通义千问 API Key（不配也能运行，系统内置高精度中文语义规则拆解兜底）。

## 三、 快速启动（免运维本地模式）

### 方式 A：零启动直接用微信开发者工具打开（离线引擎立即可玩）
1. 打开 **微信开发者工具** → 点击 **导入项目**。
2. 目录选择：`e:\雏雁\miniprogram`。
3. AppID 选择 **测试号（或保持默认 `touristappid`）** → 点击导入即可直接体验全部 5 个页面！

### 方式 B：启动 Python FastAPI 实时后端（完整数据库 + 52 条任务库 + .ics 日历 + 埋点）
```powershell
cd e:\雏雁\backend
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- 启动后在浏览器打开 `http://127.0.0.1:8000/docs` 可查看全部交互式 API 文档。
- 此时刷新微信开发者工具，首页顶部徽章会自动变为 **`实时引擎`**。

### 运行单元测试与 500 人蒙特卡洛仿真出图
```powershell
cd e:\雏雁
pytest backend/tests/test_engine.py -v
python simulation/agent_sim.py
```
仿真高清对比图将自动输出至 `simulation/output/strategy_comparison.png`。
