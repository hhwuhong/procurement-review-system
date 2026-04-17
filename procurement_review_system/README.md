# 采购文件智能评审系统

一个基于 Python + Flask 的服务端渲染 Web 系统，用于对采购文件进行自动解析、智能评审、整改反馈、版本管理、复审对比、日志留痕和统计分析。系统不依赖 OA、采购平台或档案系统，可独立本地运行。

## 1. 技术栈

- Python 3.11+
- Flask + Flask-SQLAlchemy
- Jinja2 + Bootstrap 5
- SQLite（默认）/ MySQL（可切换）
- python-docx / pdfplumber / openpyxl
- OpenAI 风格兼容 LLM API

## 2. 目录结构

```text
procurement_review_system/
  app.py
  config.py
  config.ini
  config.example.ini
  init_db.py
  requirements.txt
  README.md
  uploads/
  logs/
  instance/
  app/
    __init__.py
    extensions.py
    models/
      __init__.py
    routes/
      __init__.py
      auth.py
      dashboard.py
      projects.py
      reviews.py
      admin.py
    services/
      auth_service.py
      comparison_service.py
      dashboard_service.py
      export_service.py
      file_service.py
      llm_client.py
      log_service.py
      parser_service.py
      project_service.py
      rectification_service.py
      review_service.py
    utils/
      auth.py
      constants.py
      logging_utils.py
      template_filters.py
    prompts/
      review_system_prompt.txt
      review_user_prompt.txt
    templates/
      auth/login.html
      dashboard/index.html
      projects/list.html
      projects/form.html
      projects/detail.html
      files/preview.html
      reviews/detail.html
      rectifications/issue_detail.html
      rectifications/batch.html
      admin/users.html
      admin/user_form.html
      admin/logs.html
      admin/settings.html
      errors/403.html
    static/
      css/style.css
      js/main.js
```

## 3. 功能范围

已实现主流程闭环：

- 用户登录、退出、RBAC
- 项目创建、编辑、查询、分页
- 主文件/附件/修订版上传与版本管理
- docx/pdf/txt/xlsx 文本解析
- 提取文本预览
- 基于 Prompt 模板的 LLM 智能评审
- 评审批次与问题清单入库
- 逐条整改和批量整改
- 上传修订版后发起复审
- 简单问题对比：已解决 / 仍存在 / 新增问题
- Excel 导出问题清单
- 首页统计图表
- 操作日志与模型调用日志
- 配置状态查看

## 4. 从零启动

### 4.1 创建虚拟环境并安装依赖

```bash
cd procurement_review_system
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4.2 配置 `config.ini`

首次使用可直接保留默认 SQLite 配置。

如需启用大模型，请编辑 `config.ini`：

```ini
[llm]
base_url = https://your-openai-compatible-endpoint/v1
api_key = your-real-api-key
model = your-model-name
timeout = 60
temperature = 0.2
```

说明：

- 示例配置文件 `config.example.ini` 不包含真实密钥。
- 页面不会展示完整 `api_key`，仅显示是否已配置。
- 若 LLM 未配置且 `mock_enabled = true`，系统会自动走内置 mock 评审，便于演示全流程。
- 如希望强制使用真实模型，可将 `mock_enabled = false`。

### 4.3 初始化数据库和默认账号

```bash
python init_db.py
```

默认账号：

- 管理员：`admin / Admin@123`
- 经办人：`operator / Operator@123`
- 责任部门：`deptuser / Dept@123`

### 4.4 启动系统

```bash
python app.py
```

浏览器访问：

```text
http://127.0.0.1:5000
```

## 5. 切换数据库

默认使用 SQLite，数据库文件位于 `instance/procurement_review.db`。

如需切换到 MySQL，可修改 `config.ini`：

```ini
[database]
uri = mysql+pymysql://root:password@127.0.0.1:3306/procurement_review?charset=utf8mb4
```

然后重新执行：

```bash
python init_db.py
```

## 6. 主要说明

### 6.1 文档解析

- docx：使用 `python-docx`
- pdf：使用 `pdfplumber`
- txt：直接读取
- xlsx：使用 `openpyxl` 抽取各 Sheet 文本
- 扫描版 PDF 若提取文本为空，会提示“当前文件可能为扫描件，暂不支持 OCR”

### 6.2 智能评审

- Prompt 模板位于 `app/prompts/`
- `LLMClient` 兼容 OpenAI 风格 `/chat/completions`
- 支持 JSON 容错提取
- 支持超时、异常捕获、调用日志记录
- 支持未配置真实模型时的 mock 演示模式
- 当前 MVP 默认采用“全文截断评审”
- 代码中已预留分段评审扩展点，可后续增强

### 6.3 复审对比

- 当前使用 `dimension + section + problem 文本相似度` 的简单匹配策略
- 适合 MVP 场景，不依赖向量数据库

## 7. 安全与约束

- 使用 Flask Session 做登录态管理
- `login_required` 和 `role_required` 控制访问权限
- 密码使用 Werkzeug 哈希保存
- 上传限制文件后缀和大小
- 重要操作写入操作日志
- 模型调用写入模型调用日志

## 8. 已知简化点

- 当前未实现 OCR、异步队列、外部系统集成
- 当前未实现在线修改 Prompt 和 LLM 配置，仅支持文件方式维护
- 当前 PDF/Word 导出未实现，已实现 Excel 导出和 HTML 报告页面
- 当前问题延续关系判断为轻量级启发式算法

## 9. 验收建议

建议按以下路径验证：

1. 登录 `admin`
2. 新建项目
3. 上传 `txt/docx/pdf/xlsx` 任一文件
4. 查看解析预览
5. 在 `config.ini` 配置好大模型后发起评审
6. 查看问题清单与综合结论
7. 提交整改反馈
8. 上传修订版文件并发起复审
9. 导出 Excel
10. 查看统计页和日志页
