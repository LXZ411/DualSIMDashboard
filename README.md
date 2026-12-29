<p align="center">
  <img src="icon.png" alt="DualSIMDashboard icon" width="112" height="112">
</p>

<h1 align="center">DualSIMDashboard · 多卡运营商流量面板</h1>

<p align="center">
  <strong>一个本地运行、会话自托管的 Windows 多卡流量监控面板</strong><br>
  黑金极简界面 · 四大运营商 · 用量趋势与可撑天数看板 · 数据只留在你的电脑里
</p>

<p align="center">
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0b0b0a?logo=windows11&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="Playwright" src="https://img.shields.io/badge/Playwright-1.66.1-2EAD33?logo=playwright&logoColor=white">
  <a href="https://github.com/LXZ411/DualSIMDashboard/releases/latest"><img alt="Version" src="https://img.shields.io/badge/version-v2.6.0-e9b949"></a>
  <a href="https://github.com/LXZ411/DualSIMDashboard/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/LXZ411/DualSIMDashboard/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="License" src="https://img.shields.io/badge/License-MIT-22c55e"></a>
  <img alt="Privacy" src="https://img.shields.io/badge/Data%20Stays-Local-0ea5e9">
</p>

<p align="center">
  <a href="docs/screenshots/hero.png"><img src="docs/screenshots/hero.png" alt="DualSIMDashboard 多卡流量面板：Windows 上统一查看多张 SIM 卡的流量、通话与话费" width="100%"></a>
  <br>
  <sub><strong>主界面一览</strong>：多卡余量、通话话费、用量趋势与可撑天数看板（界面为模拟数据）</sub>
</p>

<p align="center">
  <a href="#-界面预览">界面预览</a> ·
  <a href="#-功能特性">功能特性</a> ·
  <a href="#-快速开始">快速开始</a> ·
  <a href="#-配置说明">配置说明</a> ·
  <a href="#-隐私与数据安全">隐私安全</a> ·
  <a href="#-问题排查与反馈">问题反馈</a> ·
  <a href="README.en.md">English</a>
</p>

---

## 📸 界面预览

> 以下截图来自测试副本，卡片号码与流量数据均为演示用假数据。

<table>
  <tr>
    <td colspan="2" align="center">
      <a href="docs/screenshots/trends.png"><img src="docs/screenshots/trends.png" alt="用量趋势弹窗：近 7 天日均消耗、可撑天数、用完日期与折线图" width="820"></a><br>
      <sub><strong>用量趋势</strong>：近 7 / 30 / 90 天日均消耗、预计可撑天数、用完日期与历史样本折线图</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <a href="docs/screenshots/main.png"><img src="docs/screenshots/main.png" alt="主界面：黑金主题卡片与多卡管理" width="400"></a><br>
      <sub><strong>主界面</strong>：黑金卡片、登录态管理、分类 / 排序 / 拖拽</sub>
    </td>
    <td align="center" width="50%">
      <a href="docs/screenshots/board.png"><img src="docs/screenshots/board.png" alt="用量看板：全卡可撑天数排行" width="400"></a><br>
      <sub><strong>用量看板</strong>：一张表对比所有卡的剩余流量、日均消耗与可撑天数</sub>
    </td>
  </tr>
</table>

## ✨ 功能特性

| 模块 | 能力 |
| --- | --- |
| 🗂 **多卡管理** | 卡片数量不限；支持**自定义分类 / 按运营商 / 不分类**三种视图，卡片可拖拽排序、跨分类移动，也支持 8 种快捷排序（流量 / 话费 / 通话 / 更新时间升序降序等） |
| 📡 **四家运营商适配层** | 插件式 `providers/`：**中国电信（广东）已真机实测**；中国移动 / 中国联通 / 中国广电为实验性适配（界面标注「实验性」，字段解析待真实账号校准） |
| 🔐 **一次登录，会话复用** | 首次在弹出窗口完成运营商官方登录（短信验证码 / 官方 App 扫码），登录态保存在本机独立浏览器目录中，之后刷新自动带出余量；失效时提示「登录 / 重登」 |
| 📈 **SQLite 历史与用量趋势** | 每次成功刷新自动写入 `data/history.db`（2 分钟去重、保留 180 天）；按卡查看近 7 / 30 / 90 天日均消耗、**预计可撑天数**、**预计用完日期**与折线图；支持一键导出全部历史为 **CSV / JSON** |
| 📊 **用量看板** | 全卡可撑天数排行，余量等级一目了然：`充足` / `⚠ 余量偏低` / `⚠ 即将用完` / `数据不足` |
| ⏱ **刷新读秒与进度** | 单卡刷新、登录等待和「一键刷新全部」实时显示已用时（`00:12`），批量刷新附带「第 2/4 张」进度，卡片状态胶囊同步读秒，避免长耗时被误认为卡死 |
| 🛡 **刷新容错与旧数据保护** | 单卡查询失败不影响其他卡；保留上次成功数据并显示「旧数据」标记与上次更新时间，按钮变为「重试查询」；超时/异常/串号统一记录状态 |
| 🔔 **低余量提醒** | 面板打开期间可开启系统通知：通用流量 ≤5GB 提醒一次、≤1GB 紧急提醒（每张卡每档每天最多一次） |
| 🔐 **首次使用引导** | 首次打开显示三步引导卡片；添加第一张卡后弹出下一步登录引导，可一键打开登录窗口 |
| 🩺 **脱敏日志与一键诊断包** | 日志自动脱敏（11 位手机号中间四位打码、Cookie / Token 等替换为 `***`）；刷新失败自动记录脱敏诊断 JSON；顶栏「导出诊断包」先弹隐私确认框，**默认不含页面截图**，需要排查页面问题时才勾选包含；诊断包不含登录快照与浏览器资料 |
| 🪟 **轻量独立窗口** | 自动以 Microsoft Edge 应用模式打开，无地址栏；关闭窗口闲置 75 秒后后台自动退出，不留常驻进程；提供桌面快捷方式脚本与无黑窗静默启动脚本 |
| 🏠 **纯本地运行** | 仅监听 `127.0.0.1` 回环地址；除查询时访问运营商官网外，不向任何第三方服务器上报数据 |

## 🖥️ 运行环境

| 项目 | 要求 |
| --- | --- |
| 操作系统 | Windows 10 / 11 |
| 浏览器 | 系统已安装 **Microsoft Edge**（驱动直接使用系统 Edge，无需 `playwright install` 下载 Chromium） |
| Python | **3.10 及以上**（开发与测试使用 3.12） |
| 第三方依赖 | 仅 `playwright==1.66.1`，其余全部为 Python 标准库 |

## 🚀 快速开始

### 1. 克隆并安装

```powershell
git clone https://github.com/LXZ411/DualSIMDashboard.git
cd DualSIMDashboard

python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

> 如果下载慢，可换用国内镜像：`-i https://pypi.tuna.tsinghua.edu.cn/simple`

### 2. 启动面板

```powershell
.\venv\Scripts\python.exe server.py
```

启动后会自动弹出无地址栏的 Edge 应用窗口「多卡流量面板」，默认使用 `127.0.0.1:18921`（端口被占用时自动顺延，实际端口写在 `data/server_port.txt`）。

- 想静默启动、不自动弹窗：先设置环境变量 `DSH_NO_OPEN_WINDOW=1` 再运行 `server.py`，然后手动访问 `data/server_port.txt` 里的地址。
- 想要双击启动：运行下面命令一键在桌面创建快捷方式（使用 `pythonw.exe`，无黑窗），之后双击桌面图标即可：

```powershell
.\venv\Scripts\python.exe scripts\create_desktop_shortcut.py
```

  也可以直接双击 `scripts\start_panel.vbs` 静默启动，无需创建快捷方式。

### 3. 首次使用

1. 第一次启动会自动从 `config.example.json` 生成 `data/config.json`，里面是两张**模板卡**（`18900000000` / `19900000000`）。空状态有三步引导，点「＋ 添加第一张卡」添加自己的卡，或点卡片「编辑」把模板卡改掉 / 删除。
2. 添加卡片后会弹出「下一步登录」提示，点「立即登录绑定」，在弹出的运营商官方页面完成登录（短信验证码或官方 App 扫码）。登录态保存在本机 `data/profile_cardN/`，下次刷新自动复用。
3. 回到面板点「刷新」或顶栏「一键刷新全部」。若卡片提示登录态失效，再点一次「登录 / 重登」即可；刷新期间按钮与卡片会实时读秒。
4. 多刷新几次后点卡片上的「趋势」，就能看到日均消耗、可撑天数与折线图；也可以在工具条点「用量看板」查看所有卡的对比，并导出 CSV / JSON 备份。

> ⏱ **关于估算**：可撑天数需要至少 2 条样本且跨度不小于 6 小时才会给出，所以刚装好时显示「— / 数据不足」是正常的。平时每隔几小时或每天固定时间刷新一次，估算会越来越准。

## ⚙️ 配置说明

配置文件位于 `data/config.json`（由面板界面自动维护，也可以手动编辑）。模板 `config.example.json` 如下：

```json
{
  "version": 2,
  "cards": {
    "1": {
      "label": "常用卡",
      "number": "18900000000",
      "carrier": "telecom_gd",
      "group": "自用",
      "order": 10,
      "query_url": "https://gd.189.cn/TS/cx/llcx.htm",
      "profile_dir": "data/profile_card1"
    }
  },
  "ui": {
    "group_mode": "custom",
    "sort_mode": "manual",
    "groups": ["自用"]
  },
  "window": { "width": 1000, "height": 680 }
}
```

| 字段 | 说明 |
| --- | --- |
| `cards.<id>.label` | 卡片备注名（显示在界面上） |
| `cards.<id>.number` | 本卡手机号（仅用于显示和**防串号校验**：如果登录态带出的是别的号码，会提示而不是错记到这张卡上） |
| `cards.<id>.carrier` | 运营商适配 id：`telecom_gd` / `mobile` / `unicom` / `broadnet` |
| `cards.<id>.group` | 所属分类名，空字符串表示未分类（仅 `group_mode = custom` 生效） |
| `cards.<id>.order` | 手动排序序号，越小越靠前 |
| `cards.<id>.profile_dir` | 该卡独立浏览器资料目录，用于保存登录态 |
| `ui.group_mode` | 分组方式：`custom` 自定义分类 / `carrier` 按运营商 / `none` 不分类 |
| `ui.sort_mode` | 排序：`manual` 自由排列，或 `flow_desc` / `flow_asc` / `balance_desc` / `balance_asc` / `voice_desc` / `voice_asc` / `updated_desc` |
| `window` | 应用窗口初始宽高 |

> 旧版 v1 配置（`card1` / `card2` 顶层结构）首次启动会自动迁移到 v2，无需手动修改。

## 🏢 运营商支持

| 运营商 | 适配 id | 状态 | 说明 |
| --- | --- | --- | --- |
| 中国电信（广东） | `telecom_gd` | ✅ 已真机实测 | 广东电信网上营业厅（`gd.189.cn`），可稳定获取通用 / 定向流量、剩余通话等；话费余额待补充 |
| 中国移动 | `mobile` | 🧪 实验性 | 官网入口、登录与抓包已接入，余量字段解析待真实账号样本校准（PC 登录页目前仅提供官方 App 扫码） |
| 中国联通 | `unicom` | 🧪 实验性 | 官网入口、登录与抓包已接入，余量字段解析待真实账号样本校准 |
| 中国广电 | `broadnet` | 🧪 实验性 | 同上 |

> 实验性运营商可以正常添加卡片并完成登录，但可能显示「未识别到余量数据」或「待校准」。如果你有对应运营商的卡，欢迎按下面的「问题排查与反馈」导出诊断包提交，帮助完成校准。

## 📊 趋势与可撑天数口径

- **入库**：每次成功刷新（拿到通用流量余量）后写入一条快照到 `data/history.db`；同一张卡 2 分钟内数值完全相同的样本只记一次；超过 180 天的自动清理。
- **消耗**：只累计「通用流量剩余」的**下降量**，充值、结转、套餐重置等造成的上升会被忽略。
- **日均消耗** = 窗口内累计下降量 ÷ 首末样本时间跨度（天）。
- **预计可撑天数** = 当前通用剩余 ÷ 近 N 天日均消耗；**预计用完日期** = 今天 + 可撑天数。
- **数据不足**：样本少于 2 条、跨度不足 6 小时，或窗口内没有观察到下降时，不给出估算（界面显示「—」）。
- **余量等级**：`充足`（可撑 > 7 天且剩余 > 5 GB）；`⚠ 余量偏低`（可撑 ≤ 7 天或剩余 ≤ 5 GB）；`⚠ 即将用完`（可撑 ≤ 3 天或剩余 ≤ 1 GB）；`数据不足`。
- 估算结果仅供参考，请以运营商官方数据为准。

## 🔐 隐私与数据安全

- **数据不出本机**：面板只监听 `127.0.0.1`，不会向开发者或任何第三方服务器上传数据。
- **`data/` 目录严禁提交到仓库**：`.gitignore` 已排除整个 `data/`，其中包含：
  - `config.json`（你的手机号）、`state.json`、`sample_json_card*.json`
  - `session_snapshot_card*.json`（登录态快照，含 JSESSIONID 等敏感信息）
  - `profile_card*/`（独立 Edge 浏览器资料目录，含 Cookie）
  - `history.db`（历史用量）、`app.log`（日志）、`diagnostics/`、`诊断包/`
- **日志与诊断包自动脱敏**：所有 11 位手机号中间四位打码；`cookie` / `token` / `session` / `password` / `sign` / 身份证 / 地址等字段值替换为 `***`；诊断包不包含会话快照与浏览器资料目录。
- **诊断包默认不含页面截图**：点击「导出诊断包」会先弹出确认框，默认排除失败页面截图；只有你明确勾选「同时包含失败页面截图」时才打包，因为截图来自运营商官网页面，可能包含账户信息。更多说明见 [`SECURITY.md`](SECURITY.md)。
- **分享前请留意**：即使诊断包已脱敏，公开提问前也建议自己检查一遍内容；公开贴截图时请自行打码号码、姓名与余额。

## 🩺 问题排查与反馈

| 现象 | 建议处理 |
| --- | --- |
| 卡片提示「登录态未生效 / 需要重新登录」 | 点卡片「登录 / 重登」，在弹出的官方页面完成一次登录后再点「刷新」 |
| 卡片显示「旧数据」标记 | 本次查询失败，当前展示的是上次成功数据；稍后点「重试查询」并查看错误提示，必要时重新登录 |
| 显示「未识别到余量数据」或「待校准」 | 当前运营商属于实验性或官方页面改版。请点顶栏「导出诊断包」（默认不含截图），把生成的 zip 发到 Issue；校准流程见 [`docs/CALIBRATION.md`](docs/CALIBRATION.md) |
| 趋势 / 看板显示「— · 数据不足」 | 样本少于 2 条或跨度不足 6 小时；多刷新几天即可（建议每天固定时间刷新一次） |
| 启动报错找不到 Edge | 安装或修复 Microsoft Edge，确认 `msedge.exe` 位于默认安装位置 |
| 端口被占用 | 无需处理，会自动顺延；实际端口记录在 `data/server_port.txt` |
| 其他问题 | 先看 `data/app.log`；再点顶栏「导出诊断包」，将 `data/诊断包/诊断包_*.zip` 附到 GitHub Issue |

**如何反馈问题（推荐流程）**

1. 点面板顶栏「**导出诊断包**」，在确认框中按需决定是否勾选「同时包含失败页面截图」（默认**不包含**），生成 `data/诊断包/诊断包_*.zip`（已脱敏，不含登录快照与浏览器资料）。
2. 打开 GitHub Issue，选择「🐞 Bug 反馈」模板。
3. 描述现象与复现步骤，把诊断包 zip 直接拖进 Issue 文本框上传。
4. ⚠️ 请勿在 Issue 中粘贴完整手机号、Cookie / Token，或上传未打码的账户页面截图。

## 🗺️ 架构一览

```mermaid
flowchart LR
    subgraph Local["本机 Windows（数据不出本机）"]
        UI["面板前端<br/>黑金 Web UI（Edge 应用模式）"]
        SRV["server.py<br/>127.0.0.1 本地 HTTP + API"]
        ENG["engine.py<br/>Playwright 抓取引擎"]
        PRV["providers/<br/>运营商适配层"]
        HIS["history.py<br/>SQLite 历史与趋势"]
        DIA["diagnostics.py<br/>脱敏日志 / 诊断包"]
        DATA[("data/<br/>配置 · 登录态 · history.db")]
    end
    OPS["运营商官方网厅<br/>（仅查询时由 Edge 访问）"]
    UI <-->|"fetch /api/*"| SRV
    SRV --> ENG --> PRV --> OPS
    ENG --> DATA
    ENG --> HIS --> DATA
    ENG --> DIA --> DATA
```

## 📁 目录结构

```text
DualSIMDashboard/
├─ server.py             # 本地 HTTP 服务 + 内嵌黑金前端（页面 / API / 弹窗）
├─ engine.py             # Playwright 抓取引擎、动态多卡配置 / 状态、快照与失败诊断
├─ history.py            # SQLite 历史入库去重与趋势 / 可撑天数计算
├─ diagnostics.py        # 全局脱敏日志、失败诊断记录与诊断包导出
├─ providers/            # 运营商适配层（插件式）
│  ├─ base.py            #   公共基类与接口约定
│  ├─ telecom_gd.py      #   中国电信（广东）——已实测
│  ├─ mobile.py          #   中国移动——实验性
│  ├─ unicom.py          #   中国联通——实验性
│  ├─ broadnet.py        #   中国广电——实验性
│  └─ generic.py         #   通用余量字段解析器
├─ config.example.json   # 脱敏版配置模板（v2）
├─ requirements.txt      # Python 依赖
├─ scripts/              # 静默启动脚本与一键创建桌面快捷方式脚本
├─ tests/                # 单元测试（纯标准库 unittest，无网络/无真实账号）
├─ icon.ico / icon.png   # 应用图标
├─ docs/screenshots/     # README 预览截图（演示假数据）
├─ docs/CALIBRATION.md   # 运营商适配与校准指南
├─ .github/              # Issue 模板 + GitHub Actions CI
├─ CONTRIBUTING.md       # 贡献指南
├─ SECURITY.md           # 安全与隐私策略
├─ README.en.md          # English README
├─ CHANGELOG.md          # 更新日志
├─ LICENSE               # MIT 许可证
└─ README.md
```

## 🗺️ 路线图

- [x] 多卡动态管理、分类 / 排序 / 拖拽自由排列
- [x] 中国电信（广东）真机适配与防串号校验
- [x] 脱敏日志、自动诊断与一键诊断包（默认不含截图，导出前隐私确认）
- [x] SQLite 历史记录与用量趋势 / 可撑天数看板（支持 CSV / JSON 导出）
- [x] 刷新读秒、批量进度与单卡失败隔离（旧数据标记 + 重试）
- [x] 一键创建桌面快捷方式脚本与首次使用引导
- [x] 低余量提醒（面板打开期间浏览器系统通知）
- [ ] 中国移动 / 联通 / 广电真实账号样本校准（见 [`docs/CALIBRATION.md`](docs/CALIBRATION.md)）
- [ ] 电信话费余额字段补齐
- [ ] 跨日 / 跨网络免登稳定性优化
- [ ] 多省份网厅适配与后台常驻通知

## 🤝 贡献与致谢

欢迎 Issue 和 Pull Request：新运营商适配、字段解析修复、界面改进都非常欢迎。提交前请确认**没有把 `data/`、真实手机号、Cookie、登录快照或浏览器资料目录带入提交**，并阅读 [`CONTRIBUTING.md`](CONTRIBUTING.md) 与 [`SECURITY.md`](SECURITY.md)。

## ⚠️ 免责声明

- 本项目为非官方的个人开源工具，与任何运营商均无关联，也未获得其授权或认可。
- 仅供个人学习与自用，请遵守所使用运营商的服务条款与当地法律法规，合理控制自动刷新频率。
- 流量与话费数据以运营商官方渠道为准；因使用本项目产生的任何风险与损失由使用者自行承担。

## 📄 License

[MIT](LICENSE) © 2026 [LXZ411](https://github.com/LXZ411)

<p align="center"><sub>如果这个项目对你有帮助，欢迎点一个 ⭐ Star</sub></p>