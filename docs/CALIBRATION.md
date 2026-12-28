# 运营商适配与校准指南（Calibration）

`providers/` 采用插件式适配。目前：
- **中国电信（广东）`telecom_gd`**：已用真实账号实测，可解析通用/定向流量、剩余通话、流量包明细。
- **中国移动 `mobile` / 中国联通 `unicom` / 中国广电 `broadnet`**：入口、登录、抓包、通用嗅探已接入，但字段解析尚未用真实账号校准，界面会标注「实验性 / 待核对」。

## 如何帮助校准实验性运营商

1. 在面板里添加对应运营商的卡片并完成一次登录（会话保存在本机，不会上传）。
2. 点「刷新」，如果提示「未识别到余量数据」或「待核对」，面板会把脱敏后的接口响应样本保存到 `data/sample_json_cardN.json`。
3. 点顶栏「导出诊断包」：
   - 默认包已包含 `samples/*.sanitized.json`（脱敏后的抓包样本）与脱敏诊断记录，**不包含截图**；
   - 只有你确认需要排查页面停留在登录页/验证码页/拦截页/改版时，才在弹窗里勾选「同时包含失败页面截图」；
   - 诊断包不包含登录快照与浏览器资料目录。
4. 在 GitHub Issue 中上传诊断包，并说明运营商、页面停留状态、期望看到哪些字段（通用流量 / 定向流量 / 剩余通话 / 话费余额）。

## 编写一个新适配器

1. 在 `providers/` 新建 `xxx.py`，继承 `CarrierProvider`：
   - 设置元数据：`id / name / short / color / hall_url / login_url / query_url / experimental / login_tip`；
   - 实现 `match_response(url, resource_type)`：判断响应是否属于该运营商的业务接口；
   - 实现 `parse(bag, expected_number)`：从响应与页面样本中解析余量，返回统一字段：
     `flow_gb / total_gb / used_gb / dir_flow_gb / dir_total_gb / voice_min / balance / packages / curr_num`；
   - 检测到登录态对应号码与卡片号码不一致时返回 `{"wrong_number": True, "actual_number": "..."}`（防串号）。
2. 在 `providers/__init__.py` 的 `_PROVIDER_CLASSES` 中注册。
3. 未用真实账号验证前请保持 `experimental = True`，解析失败时不要覆盖旧数据。
4. 在 `tests/test_providers.py` 中补充合成/脱敏样本测试，并确保 `python -m unittest discover -s tests -v` 全部通过。

## 多省份网厅

当前仅广东电信（`gd.189.cn`）做了专门适配。其他省份网厅的接口与页面结构可能不同，建议按「一个省份一个 provider id（例如 `telecom_zj`）」的方式新增，而不是在现有适配器里堆叠猜测规则；欢迎提交脱敏样本与 PR。