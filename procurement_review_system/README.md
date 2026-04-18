# 采购文件智能评审系统

一个基于 `Python + Flask + SQLAlchemy + Jinja2 + Bootstrap 5` 的服务端渲染系统，用于完成采购项目管理、文件上传、文档解析、智能评审、整改反馈、复审对比、日志留痕、导出，以及新增的“在线标注查看”和“合规点逐项审查”能力。系统默认使用 SQLite，不依赖任何外部业务系统接口。

## 1. 技术栈

- Python 3.11+
- Flask Blueprint
- Flask-SQLAlchemy / SQLAlchemy
- Jinja2 + Bootstrap 5
- SQLite（默认）/ MySQL（可切换）
- python-docx / pdfplumber / openpyxl
- OpenAI 风格兼容 LLM API

## 2. 新增能力概览

本次增量开发保留原有主流程，并新增两类核心能力：

- 采购文件在线查看与风险高亮标注
  - 支持 `doc/docx/pdf` 在线解析与正文展示
  - 评审问题入库时保存原文片段、偏移量、段落序号、页码、锚文本、颜色
  - 在正文中以不同颜色高亮财务、审计、法规风险
  - 支持高亮详情面板、维度筛选、高亮开关、上一条/下一条跳转、右侧风险定位
  - 支持按评审批次切换查看不同版本文件对应的高亮结果
- 合规点表格配置与逐项 AI 审查
  - 新增合规点管理后台
  - 支持列表、增删改、启停、排序、筛选、Excel 导入、模板下载
  - AI 评审时自动加载启用且适用的合规点，逐项返回审查结论
  - 每个评审批次可查看和导出合规点审查结果 Excel

## 3. 目录结构

```text
procurement_review_system/
  app.py
  config.py
  config.ini
  config.example.ini
  init_db.py
  requirements.txt
  README.md
  app/
    __init__.py
    extensions.py
    models/
      __init__.py
    prompts/
      review_system_prompt.txt
      review_user_prompt.txt
    routes/
      __init__.py
      admin.py
      auth.py
      dashboard.py
      projects.py
      reviews.py
    services/
      annotation_service.py
      auth_service.py
      comparison_service.py
      compliance_service.py
      dashboard_service.py
      export_service.py
      file_service.py
      llm_client.py
      log_service.py
      parser_service.py
      project_service.py
      rectification_service.py
      review_service.py
      schema_service.py
    static/
      css/style.css
      js/main.js
    templates/
      admin/
        compliance_form.html
        compliance_import.html
        compliance_list.html
        logs.html
        settings.html
        user_form.html
        users.html
      auth/login.html
      dashboard/index.html
      errors/403.html
      files/preview.html
      projects/
        detail.html
        form.html
        list.html
      rectifications/
        batch.html
        issue_detail.html
      reviews/
        compliance_results.html
        detail.html
        document_view.html
        report.html
      base.html
```

## 4. 主要功能

### 4.1 原有主流程

- 用户登录、退出、RBAC
- 项目创建、编辑、查询、分页
- 主文件/附件/修订版上传与版本管理
- 文档解析、文本预览
- 基于 Prompt 模板的 LLM 智能评审
- 评审批次与问题清单入库
- 整改反馈、批量整改
- 复审对比
- Excel 导出问题清单
- 统计分析、操作日志、模型调用日志

### 4.2 文件在线查看与高亮

- `docx` 使用 `python-docx` 解析
- `doc` 优先使用 macOS 自带 `textutil` 转文本解析
- `pdf` 使用 `pdfplumber` 提取文本并按页保留页码信息
- 解析后保存：
  - `text_content`
  - `paragraphs_json`
  - `display_html`
  - `sections_json`
- 高亮颜色规则：
  - 财务：橙色
  - 审计：蓝色
  - 法规：红色
- 点击正文高亮或右侧风险项，可查看：
  - 所属维度
  - 风险等级
  - 问题描述
  - 依据说明
  - 修改建议
  - 是否必须整改
  - 置信度

### 4.3 合规点管理与审查

- 新增数据表：
  - `compliance_points`
  - `compliance_review_results`
- 合规点管理仅管理员可维护
- 经办人和责任部门可查看合规点审查结果
- 智能评审时会按项目采购方式、项目类别加载适用合规点
- LLM 输出新增 `compliance_reviews` 数组
- 批次页面支持查看、筛选、导出合规点审查结果

## 5. 从零启动

### 5.1 创建虚拟环境并安装依赖

```bash
cd procurement_review_system
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 5.2 配置 `config.ini`

首次使用可直接保留默认 SQLite 配置。

如需启用大模型，请编辑 `config.ini`：

```ini
[llm]
base_url = https://your-openai-compatible-endpoint/v1
api_key = your-real-api-key
model = your-model-name
timeout = 60
temperature = 0.2
mock_enabled = true
```

说明：

- 示例配置文件 `config.example.ini` 不包含真实密钥。
- 模型配置继续通过 `ini` 文件维护，代码中未硬编码。
- 若 LLM 未配置且 `mock_enabled = true`，系统会自动走 mock 评审，便于联调全流程。

### 5.3 初始化数据库和示例数据

```bash
python init_db.py
```

初始化内容包括：

- 默认角色
- 默认账号
- 示例项目
- 3 条示例合规点

默认账号：

- 管理员：`admin / Admin@123`
- 经办人：`operator / Operator@123`
- 责任部门：`deptuser / Dept@123`

### 5.4 启动系统

```bash
python app.py
```

浏览器访问：

```text
http://127.0.0.1:5000
```

## 6. 合规点 Excel 导入说明

系统支持管理员通过 Excel 批量导入合规点。

操作路径：

1. 登录管理员账号
2. 进入“合规点管理”
3. 点击“批量导入”
4. 下载模板并整理 Excel
5. 上传 Excel 导入

注意事项：

- 初始合规点若来源于附图，请先人工整理为 Excel，再导入系统。
- 系统不会把附图内容硬编码到代码中。
- 后续如需 OCR 转表，可在当前结构上继续扩展，但本次未强制实现 OCR 自动建表。
- 同一 `point_code` 再次导入时会执行更新。

## 7. 文档解析与在线展示说明

- 默认允许上传：`doc, docx, pdf, txt, xlsx`
- `doc` 在线查看采用简化方案：通过 `textutil` 转文本后生成 HTML 展示
- `docx` 和 `pdf` 会尽量保留段落结构，便于高亮定位
- 扫描版 PDF 若无法提取文本，会提示暂不支持 OCR
- 文件查看页面支持：
  - 全部高亮 / 仅看财务 / 仅看审计 / 仅看法规
  - 高亮开关
  - 上一条 / 下一条风险
  - 右侧风险面板点击定位
  - 按评审批次切换版本查看

## 8. Prompt 模板说明

Prompt 模板位于 `app/prompts/`：

- `review_system_prompt.txt`
- `review_user_prompt.txt`

当前模板已支持：

- 先识别采购文件条款
- 再结合合规点表格逐项判断
- 明确区分财务、审计、法规维度
- 尽量返回原文片段
- 输出中文合法 JSON
- 禁止编造法规条文
- 依据不足时输出“依据不足，建议人工确认”

## 9. 切换数据库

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

## 10. 已知简化点

- 当前未实现 OCR、异步队列、外部系统集成
- `doc` 在线展示依赖本机可用的 `textutil` 转换能力
- PDF 当前采用文本解析后 HTML 展示，高亮定位以文本与段落匹配为主
- 高亮冲突段落初版按主高亮展示，同时在详情中展示关联命中项
- 旧数据库通过启动时自动补字段兼容，复杂结构变更仍建议重新执行 `init_db.py`

## 11. 验收建议

建议按以下路径验证：

1. 登录 `admin`
2. 查看“合规点管理”，下载模板或导入 Excel
3. 新建项目或使用示例项目
4. 上传 `doc/docx/pdf` 文件
5. 查看解析预览
6. 发起智能评审
7. 查看评审结果页
8. 点击“查看带标注文件”
9. 查看“合规点结果”并导出 Excel
10. 提交整改反馈，上传修订版并发起复审
