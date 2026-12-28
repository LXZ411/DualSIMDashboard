# 贡献指南（Contributing）

感谢你愿意改进 DualSIMDashboard！这是一个本地运行的小工具，欢迎提交 Issue 和 Pull Request。

## 提交前必读

1. **不要提交任何隐私数据**：`data/` 已列入 `.gitignore`，请确认 `git status` 中没有 `config.json`、`state.json`、`session_snapshot_*.json`、`profile_card*/`、`history.db`、`app.log`、诊断包或截图。
2. **不要提交真实手机号**：测试样例、截图、Issue 描述和提交信息里都不要出现真实号码；需要示例时使用 `138****0000` 或在测试中构造假数据。
3. **保持纯本地定位**：不要加入云同步、第三方统计或向外部服务器上报数据的逻辑。
4. **修改解析规则时附带脱敏样本测试**：在 `tests/` 中为 `providers/` 的改动补充基于脱敏/合成数据的用例。

## 本地开发与测试

```powershell
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

- Python 3.10+，核心依赖只有 `playwright==1.66.1`，其余使用标准库。
- 单元测试不依赖浏览器、网络或真实账号，提交前请确保全部通过。
- 修改 `server.py` 内嵌前端后，建议在本地启动面板手动点一遍相关界面（或使用模拟状态做一次无头浏览器截图检查）。

## 提交 Pull Request

- 一个 PR 聚焦一件事，说明改动目的、影响范围和验证方式。
- 界面改动建议附上脱敏截图；涉及隐私、诊断包、日志格式的改动请在描述中说明隐私影响。
- 提交信息建议使用简洁的中文或英文描述，例如 `fix: 修复某个运营商字段解析`。
- 提交即表示你同意以 MIT 许可证发布你的贡献。

## 新增运营商适配

请先阅读 [`docs/CALIBRATION.md`](docs/CALIBRATION.md)。新增适配放在 `providers/` 下，继承 `CarrierProvider`，并在 `providers/__init__.py` 注册；未用真实账号校准前请把 `experimental = True`，界面会自动标注「实验性」。

## 报告问题

请使用仓库的 Issue 模板，并优先在面板里点「导出诊断包」：
- 诊断包默认**不含**失败页面截图；如果问题明显是页面停留在登录页/验证码页/拦截页，可以在导出确认框里手动勾选包含截图；
- 上传前请自己检查一遍内容，不要上传完整手机号、Cookie、Token 或未打码的账户页面。