# 采购文件智能评审系统

一个基于 `Python + Flask + SQLAlchemy + Jinja2 + Bootstrap 5` 的服务端渲染系统。当前版本在保留原有 AI 辅助评审、合规点、高亮标注能力的基础上，已支持“项目数据接入 + 三类采购项目管理 + AI 初步预审 + 人工评审流转”主流程。

## 1. 技术栈与约束

- Python + Flask + SQLAlchemy + Jinja2 + Bootstrap 5
- Flask Blueprint + service 分层
- SQLite 默认数据库，可切换 MySQL
- 配置文件使用 `config.ini`
- 不做前后端分离
- 不接入其他外部系统
- 为后续简道云接口接入预留配置项和适配层

## 2. 本次新增能力

### 2.1 项目数据接入

- 手动录入项目
- Excel 批量导入项目
- 简道云同步占位入口与服务适配层

### 2.2 三类采购项目

- 库内供应商：`internal_supplier`
- 公开招标：`public_bidding`
- 电商采购：`ecommerce`

### 2.3 人工评审主流程

- 采购员发起
- AI 初步预审
- 采购管理员查看 AI 结果并分派
- 财务评审员评审
- 法规评审员评审
- 审计评审员评审
- 采购员修改并重新提交
- 审计员确认
- 采购管理员最终确认

### 2.4 AI 辅助能力保留

- AI 初步预审
- 智能评审
- 合规点逐项审查
- 在线高亮查看采购文件
- 问题清单与合规点结果导出

### 2.5 本次继续新增

- 项目列表支持批量设置状态
- 管理员支持逻辑删除项目
- 新增“大模型配置”菜单，仅系统管理员可见
- 大模型接口配置仅允许通过页面维护并存入数据库
- 任意时刻只允许一个大模型配置处于启用状态
- 项目列表支持每页 `10/20/50/100` 条切换
- 项目列表支持自定义输入每页显示条数，默认回退 `20`
- 项目列表改为更紧凑的表格布局，长文本悬浮可查看完整内容
- 项目列表支持项目编号小字号单行显示，超长时自动简化为数字部分
- 项目列表和项目详情页删除操作改为独立表单提交并带确认弹窗
- 左侧菜单支持收缩/展开并记住状态
- 用户管理等页面统一以中文显示角色名称
- 采购文件 AI 评审 UI 已并入 Flask 原后台模板，不再依赖独立 Next.js 原型服务
- 项目详情、AI 评审批次、评审报告页面已统一为新版后台管理视觉，同时保留原文件上传、AI 评审、报告导出接口

### 2.6 DashScope 大模型配置

- 系统默认大模型提供方已切换为 `阿里云 DashScope Compatible`
- 默认模型为 `qwen3.6-plus`
- 默认 Base URL 为 `https://dashscope.aliyuncs.com/compatible-mode/v1`
- 请求时会保留页面填写的原始 Base URL，并自动解析为实际的 Chat Completions endpoint
- API Key 不再从 `config.ini` 或环境变量读取，统一由页面输入后加密存库
- 历史明文 Key 会在启动时自动迁移为加密存储
- 鉴权恢复会重新读取数据库中的最新启用配置，并按数据库配置顺序尝试切换可用 Key
- 请求头统一使用：
  - `Authorization: Bearer <DASHSCOPE_API_KEY>`
  - `Content-Type: application/json`
- 详细部署说明见：
  - `docs/llm_dashscope_deployment.md`
- 测试报告见：
  - `docs/llm_dashscope_test_report.md`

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
      procurement-review.prompt.txt
      pre_review_system_prompt.txt
      pre_review_user_prompt.txt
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
      ai_pre_review_service.py
      annotation_service.py
      auth_service.py
      comparison_service.py
      compliance_service.py
      dashboard_service.py
      excel_import_service.py
      export_service.py
      file_service.py
      jdy_sync_service.py
      llm_client.py
      llm_config_service.py
      log_service.py
      parser_service.py
      project_import_service.py
      project_service.py
      rectification_service.py
      review_service.py
      schema_service.py
      workflow_service.py
    templates/
      admin/
        llm_config_detail.html
        llm_config_form.html
        llm_config_list.html
      dashboard/index.html
      projects/
        ai_pre_review_document.html
        ai_pre_review_result.html
        assign.html
        audit_confirm.html
        detail.html
        final_confirm.html
        form.html
        import_excel.html
        import_logs.html
        jdy_sync.html
        list.html
        review_form.html
        revision.html
        todos.html
        workflow_logs.html
      reviews/
        detail.html
        document_view.html
        compliance_results.html
```

## 4. 数据模型调整

### 4.1 项目主表 `projects`

当前项目主表已支持：

- `project_name`
- `project_code`
- `procurement_type`
- `source_type`
- `category_level1`
- `applicant`
- `project_date`
- `procurement_method`
- `budget_amount`
- `department`
- `approval_ref_no`
- `current_status`
- `current_node`

同时保留旧字段用于兼容原有流程，例如：

- `name`
- `status`
- `project_category`
- `operator_name`

### 4.2 新增数据表

- `ai_pre_reviews`
- `ai_pre_review_items`
- `project_import_logs`
- `review_assignments`
- `review_records`
- `workflow_logs`
- `llm_configs`
- `project_type_internal_supplier_ext`
- `project_type_public_bidding_ext`
- `project_type_ecommerce_ext`
- `jdy_sync_logs`

### 4.3 保留原有 AI 数据表

- `review_batches`
- `review_issues`
- `compliance_points`
- `compliance_review_results`

## 5. 角色与权限

### 5.1 业务角色

- `purchaser`：采购员
- `purchase_admin`：采购管理员
- `finance_reviewer`：财务评审员
- `legal_reviewer`：法规评审员
- `audit_reviewer`：审计评审员
- `admin`：系统超级管理员

### 5.2 权限说明

- 采购员：手动创建、Excel 导入、查看自己发起项目、上传修改文件、提交修改完成
- 采购管理员：查看全部项目、分派评审员、查看所有人工/AI 结果、最终确认
- 财务评审员：查看分派给自己的财务评审任务并提交意见
- 法规评审员：查看分派给自己的法规评审任务并提交意见
- 审计评审员：提交审计评审意见，并执行审计确认

## 6. 流程状态机

系统使用 `current_status` 保存内部流程节点，界面展示为精简后的项目状态：

- 草稿：`draft`
- 待AI预审：`pending_review`
- AI预审中：`ai_pre_reviewing`
- AI预审失败：`ai_pre_review_failed`
- 待分派：`pending_assignment`
- 人工评审中：`finance_reviewing` / `legal_reviewing` / `audit_reviewing`
- 待修改：`waiting_revision`，兼容历史 `rejected`
- 待确认：`waiting_audit_confirm` / `waiting_admin_confirm`
- 已完成：`completed`，兼容历史 `reviewed` / `archived`

`status` 字段保留为中文展示兼容字段，业务判断以 `current_status/current_node` 为准。

## 7. 批量状态与逻辑删除

### 7.1 批量设置项目状态

- 项目列表页支持勾选多个项目
- 采购管理员或系统管理员可批量设置状态，批量入口仅保留草稿、待AI预审、AI预审失败、待分派、待修改、待审计确认、待最终确认、已完成等可维护状态
- 支持填写备注
- 会同步记录 `workflow_logs` 与 `operation_logs`

### 7.2 项目删除

- 当前采用逻辑删除
- `projects` 表新增：
  - `is_deleted`
  - `deleted_at`
  - `deleted_by`
- 删除后：
  - 默认列表、首页、待办、详情不再展示
  - 关联 AI 初审、人工评审、文件、日志等数据仍保留
  - 管理员可通过列表筛选查看已删除项目
- 删除入口：
  - 项目列表页“更多 -> 删除项目”
  - 项目详情页“删除项目”
- 删除链路：
  - 前端使用独立 `form + POST`
  - 删除成功后返回项目列表并显示成功提示
  - 删除失败时显示错误提示，不静默吞掉异常
  - 同步写入 `workflow_logs` 与 `operation_logs`

### 7.3 项目列表分页条数

- 项目列表页支持自定义输入每页显示条数
- 后端会校验正整数范围，默认最小 `1`、最大 `500`
- 非法值会自动回退到默认值 `20`
- 分页、筛选、每页条数会通过 query string 共同保留
- 默认每页显示 `20` 条，可在代码中通过 `ProjectService.DEFAULT_PER_PAGE` 调整

## 8. 三类 Excel 导入

### 7.1 导入入口

- 页面路径：项目管理 -> `Excel 导入`
- 先选择采购类型，再上传对应模板文件

### 7.2 已支持模板

- 库内供应商模板
- 公开招标模板
- 电商采购模板

### 7.3 导入能力

- 字段校验
- 空值容错
- 日期解析
- 重复项目识别
- 导入结果日志
- 失败明细记录
- 三类模板下载

## 9. 简道云接口预留

### 8.1 配置项

在 `config.ini` 中新增：

```ini
[jdy]
enabled = false
app_id =
entry_id =
api_key =
api_secret =
base_url =
```

### 8.2 占位服务

已新增 `JdySyncService`，包含：

- `fetch_projects()`
- `fetch_project_detail()`
- `sync_to_local()`

当前为占位实现，会提示：

`简道云接口暂未配置，当前仅支持手动录入和 Excel 导入`

## 10. 首页与待办

### 9.1 首页

首页已支持：

- 三类采购项目总数卡片
- 每类项目状态分布
- 按采购类型、状态、来源、时间区间筛选
- 三类项目最近列表
- AI 辅助问题维度分布图
- AI 预审后的问题数量可在待办和详情页快速查看

### 9.2 我的待办

根据当前登录角色自动展示：

- 采购员：待修改项目、我发起的项目
- 采购管理员：待评审/待分派、待最终确认
- 财务评审员：待财务评审任务
- 法规评审员：待法规评审任务
- 审计评审员：待审计评审、待审计确认任务

## 11. AI 初步预审与在线查看

当前支持 AI 初步预审：

- 手动触发：项目详情页“执行 AI 初步评审”
- 自动触发扩展点：`config.ini` 中 `ai_pre_review_auto = true`
- AI 必须依据合规点表格执行预审
- 按财务、法规、审计三个维度输出预审结果
- 生成采购文件正文高亮和右侧风险面板
- AI 结果仅作辅助建议，最终结论以人工评审员确认为准

合规点审查结论采用行动化口径：

- 符合要求：文件已明确覆盖该合规点，AI 未发现明显偏离或缺失
- 建议修改：文件已有相关表述，但存在明确缺陷、冲突、限制性或执行风险
- 建议补充：未找到足以覆盖该合规点的内容，应补充相关条款
- 需人工确认：文本证据不足、表述边界不清或需结合外部材料判断

原有 AI 能力仍保留：

- `doc/docx/pdf` 在线查看
- 风险高亮标注
- 合规点逐项审查
- Excel 导出问题清单
- 合规点结果导出

人工评审页面中可直接查看本专业 AI 初审结果、高亮正文和合规点审查结果，最终结论仍以人工评审提交为准。

## 12. 大模型配置

系统管理员可通过左侧菜单“`大模型配置`”维护模型连接参数：

- 配置名称
- 提供方名称
- 接口地址 `base_url`
- API Key
- 模型编码 `model`
- 是否启用
- 超时时间
- temperature
- 备注

使用规则：

- 列表页不会明文展示 API Key，仅显示脱敏结果
- 编辑页中 API Key 留空表示沿用原值
- 启用某条配置时，系统会自动停用其他配置
- 删除启用中的配置前必须先停用
- 非系统管理员菜单不可见，直接访问 URL 会返回 403

AI 配置读取优先级：

1. 仅读取数据库中“已启用”的大模型配置
2. 若数据库不存在启用配置，则提示管理员先在页面中录入并启用配置
3. API Key 通过页面提交后会使用系统 `SECRET_KEY` 加密存储
4. 鉴权失败时会重新读取数据库中的最新配置并尝试切换其他数据库配置

## 13. 从零启动

### 13.1 安装依赖

```bash
cd procurement_review_system
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 13.2 初始化数据库

```bash
python init_db.py
```

初始化内容包括：

- 默认角色
- 默认用户
- 3 个示例项目
- 3 条示例合规点
- AI 预审流程相关表结构
- 大模型配置表结构

默认账号：

- 管理员：`admin / Admin@123`
- 采购员：`purchaser / Purchaser@123`
- 采购管理员：`purchaseadmin / PurchaseAdmin@123`
- 财务评审员：`finance / Finance@123`
- 法规评审员：`legal / Legal@123`
- 审计评审员：`audit / Audit@123`

### 13.3 启动系统

```bash
python app.py
```

浏览器访问：

```text
http://127.0.0.1:5088
```

## 14. 说明与简化点

- `doc` 在线展示依赖 macOS `textutil`
- 简道云仅预留配置和服务结构，本次不做真实外部联调
- 多评审角色当前采用“统一项目主状态 + 具体分派记录/评审记录”实现
- AI 预审默认手动触发，便于导入和批量建项时避免阻塞；已预留自动触发开关
- AI 预审结果与人工评审记录分开保存，保留 AI 原始建议，不覆盖人工最终意见
- 大模型配置表使用系统 `SECRET_KEY` 对 API Key 加密存储，页面和日志中仅展示脱敏结果
- 左侧菜单收缩状态使用浏览器 `localStorage` 保存
- 旧数据库通过启动时自动补字段兼容，但推荐开发联调时重新执行 `init_db.py`

## 15. 验收建议

建议按以下路径验证：

1. 登录 `purchaseadmin` 或 `admin`
2. 进入“Excel 导入”下载三类模板
3. 使用“手动新建项目”创建项目或执行 Excel 导入
4. 在首页查看三类项目数量与状态分布
5. 上传主采购文件
6. 在项目详情执行“AI 初步评审”
7. 查看 AI 初审结果页和带高亮文件页
8. 采购管理员分派财务、法规、审计评审员
9. 使用三类评审员账号分别基于 AI 结果提交意见
10. 使用采购员账号提交修改完成
11. 使用审计员账号执行审计确认
12. 使用采购管理员账号执行最终确认
13. 在项目列表切换每页显示条数，确认分页和筛选条件会一起保留
14. 在项目列表勾选多个项目执行批量设置状态
15. 使用 `admin` 账号进入“大模型配置”，新增两条配置并验证只有一条可启用
16. 停用数据库启用配置后，验证系统会提示先重新在页面中启用可用配置
15. 从项目列表页或项目详情页删除一个测试项目，确认默认列表和首页中不再出现，且页面会显示删除成功提示
