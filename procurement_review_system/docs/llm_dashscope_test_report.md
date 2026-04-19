# DashScope 测试报告

## 1. 测试范围

本次针对 DashScope 兼容接入完成以下验证：

- 默认模型与默认 Base URL 是否已切换为 DashScope + `qwen3.6-plus`
- AI 请求是否直接使用页面保存的原始接口地址
- API Key 是否通过页面录入后加密存储到数据库
- 请求头是否使用 `Authorization: Bearer <API_KEY>`
- 请求体是否包含 `model`、`messages`、`max_tokens`、`stream`
- JSON 输出模式下是否发送 `response_format={"type":"json_object"}`
- 接口不支持 `response_format` 时是否自动降级重试
- 认证失败场景是否能返回清晰错误信息
- 空 `content` 时是否可回退提取 `reasoning_content`

## 2. 自动化测试

测试文件：

- `tests/test_llm_dashscope.py`

执行命令：

```bash
.venv/bin/python -m unittest tests/test_llm_dashscope.py
```

覆盖点：

- 原始接口地址直连
- API Key 加密/解密
- Bearer 请求头
- DashScope 请求体构造
- `response_format` 降级重试
- 认证失败错误提示
- 响应解析兜底

## 3. 本地静态验证

建议执行：

```bash
python3 -m py_compile app/utils/llm.py app/services/llm_client.py app/services/llm_config_service.py config.py
```

## 4. 开发环境联调结果

当前代码侧已完成：

- DashScope 默认配置切换
- 大模型文件配置来源移除
- 原始接口地址直发
- DashScope 兼容请求体发送
- 网络异常、认证失败、超时等错误处理增强
- 请求/响应摘要日志增强

说明：

- 当前仓库内数据库启用配置示例为 `https://dashscope.aliyuncs.com/compatible-mode/v1 + qwen3.6-plus`
- 是否能完成真实文本生成/对话，仍取决于实际 API Key、网络和 DashScope 账号权限

## 5. 生产环境验证结论

当前会话未直接连接生产环境，也未消耗真实 DashScope 配额，因此以下项目需上线前由运维或业务环境补充确认：

- 真实 API Key 可用性
- 生产网络连通性
- 模型权限
- 高并发或长文本场景稳定性

## 6. 建议验收项

1. 管理后台保存 DashScope 配置成功
2. AI 初步评审可正常返回 JSON
3. 人工评审与复审共用同一配置正常调用
4. 日志中可查看请求摘要、响应摘要和错误原因
