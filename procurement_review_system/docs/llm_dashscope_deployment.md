# DashScope 部署说明

## 1. 目标配置

- 提供方：`阿里云 DashScope Compatible`
- 模型：`qwen3.6-plus`
- 接口地址示例：`https://dashscope.aliyuncs.com/compatible-mode/v1`
- 认证方式：`Authorization: Bearer <DASHSCOPE_API_KEY>`

## 2. 页面配置

系统不再从 `config.ini` 或环境变量读取大模型 API Key。

请在管理员页面的“大模型配置”中填写以下内容：

- 接口地址：按实际服务端要求填写原始可访问地址
- 模型：`qwen3.6-plus`
- API Key：有效的 DashScope Key
- 超时时间：如 `60`
- Max Tokens：如 `1000`
- Temperature：如 `0.2`

说明：

- API Key 只允许通过页面输入
- API Key 提交后会用系统 `SECRET_KEY` 加密存入数据库
- 启用中的数据库配置是系统唯一的运行时来源

## 3. 管理后台配置

进入“系统管理 -> 大模型配置”后，建议填写：

- 配置名称：`DashScope-qwen3.6-plus`
- 提供方名称：`阿里云 DashScope Compatible`
- 模型编码：`qwen3.6-plus`
- Base URL：`https://dashscope.aliyuncs.com/compatible-mode/v1`
- API Key：阿里云 DashScope Key
- Max Tokens：按业务场景调整，默认 `1000`

系统会保留页面中保存的原始 Base URL，并按以下规则生成实际请求地址：

- 若填写的是 `.../compatible-mode/v1` 或 `.../v1`，系统会自动补齐为 `/chat/completions`
- 若填写的已经是完整 endpoint，例如 `.../chat/completions`，系统会直接使用该地址

系统会自动：

- 使用 `Bearer` 认证头
- 在 401/403 时记录鉴权告警，并尝试重新读取数据库中的最新配置

## 4. 开发环境验证步骤

1. 进入后台启用 DashScope 数据库配置
2. 重启 Flask 服务
3. 在项目详情页执行“AI 初步评审”
4. 检查：
   - 页面是否返回 AI 结果
   - `LLMCallLog` 是否记录请求摘要与响应摘要
   - 日志中是否出现认证失败、超时或连接失败提示

## 5. 生产环境上线检查项

1. 确认生产环境网络可访问 `dashscope.aliyuncs.com`
2. 确认 API Key 仅通过后台页面录入，不写入版本库或配置文件
3. 确认代理、防火墙和 DNS 不拦截 HTTPS 请求
4. 确认 `timeout`、`max_tokens` 满足业务场景
5. 上线后执行一次真实 AI 初评并检查：
   - 业务页面返回正常
   - `LLMCallLog` 写入正常
   - `workflow_logs` 状态流转正常

## 6. 故障排查

- `401/403`：检查 API Key 或模型访问权限
- `404`：检查你在页面中填写的原始接口地址是否正确且可访问
- `连接失败`：检查网络、DNS、代理
- `请求超时`：检查网络质量、超时时间、模型响应时长
- `assistant 文本为空`：查看 `LLMCallLog.response_summary` 中的 `finish_reason`、`message_keys`、`content_preview`、`body_preview`
