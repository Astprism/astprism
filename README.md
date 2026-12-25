# AstPrism · 辽宁省招聘公告监测（AstPrism 的第一个模块）

> 盯住官方，公告不漏。

AstPrism 综合站的第一个完整模块：辽宁招聘公告监测。站点地址将是 `https://<你的GitHub用户名>.github.io/astprism/`（或以后绑定的 `astprism.com`）。  

招聘监测模块目前位于站点根路径；综合门户和后续模块将在确认模块清单后接入。  
按 **国考 → 省考 → 事业编 → 选调生 → 教师招聘 → 医疗卫生招聘 → 军队文职 → 国企 → 银行** 九类整理；每条公告点开后是整理后的关键要求、附件和官方原文链接。

站点是纯静态页面，**数据每天由云端定时任务更新**，不依赖个人电脑开机（前提：按下方「上线」一节完成一次部署）。

---

## 已实现

- 38 个官方渠道入口，按 Excel 的九类归组；其中 **26 个渠道接入自动监测**（共 36 个采集源），其余 12 个仅提供官网直达入口。
- 分类页只显示所选年份（默认今年）已发布的公告标题，按发布日期从近到远。
- 公告详情页整理：报名时间、招聘人数、学历要求、专业要求、年龄要求、报名方式、考试时间、其他条件；并保留官方原文链接、附件和原文摘录。
- 站内搜索：标题、单位、专业、学历、摘要、正文关键词；支持多关键词空格 AND、分类筛选、年份筛选、关键词高亮、首页输入联想。
- 自动更新：每天 **08:30、13:00（北京时间）** 通过 GitHub Actions 重新采集并部署。
- 栏目与入口：首页、九类招聘、最新公告、官方渠道总表、搜索、公告详情。
- 每年数据自动归档：详情页和搜索可按年份切换，采集器保留往年数据。
- 透明状态：首页右上角显示同步状态；官方渠道页显示每个渠道是自动、直达还是临时异常；采集源失败时保留上一次数据，不会把旧公告清空。
- 当前数据以 [web/data/meta.json](web/data/meta.json) 为准。

## 迁移到另一台电脑

只用另一台电脑完成 GitHub 部署时，不需要 DSH，也不需要本机环境：

1. 把 [astprism-site.zip](astprism-site.zip) 复制到另一台电脑（U 盘、网盘、微信文件传输均可）。
2. 右键压缩包 → **全部解压缩**，得到 `astprism` 文件夹。
3. 确保那台电脑有 Python 3：从 python.org 安装，安装时勾选 **Add python.exe to PATH**。
4. 在那台电脑的 GitHub 上创建 public 仓库 `astprism`，并创建临时令牌。
5. 双击解压目录里的 `publish-to-github.bat`，粘贴令牌并回车。
6. 等 1–3 分钟，打开 `https://<该GitHub用户名>.github.io/astprism/`。

如果那台电脑没有 Python，但它装了 GitHub Desktop，也可以：用 GitHub Desktop 克隆仓库 → 把解压后的项目文件复制进去 → Commit → Push → 在仓库 Settings → Pages 选择 GitHub Actions → 在 Actions 页手动运行“每日更新公告并部署”。两种方式后续都以 GitHub 上的仓库为准。

## 本地预览

在项目根目录执行：

```powershell
python serve.py
```

打开 <http://127.0.0.1:8765/>。服务器只读取 `web/` 目录；按 Ctrl+C 结束。

> 如果网站已经上线，本地预览只用于检查；需要关闭本地的 `serve.py` 不影响线上站点。

## 上线（必须完成这一步，才能“电脑关机也在运行”）

线上需要两样东西：**一个长期在线的托管** + **一条能长期保留 astprism 的链接**。  
当前代码已经完全适配 GitHub Pages + GitHub Actions，一次部署后由 GitHub 负责运行，本机不需要开机。

### 方案 A：免费子域名（推荐先做，保留 astprism）

前提：有 GitHub 账号。创建一个 **public** 仓库，仓库名用 `astprism`。

1. 把本项目全部文件推送到该仓库。
2. 进入仓库 **Settings → Pages → Build and deployment → Source**，选择 **GitHub Actions**。
3. 进入 **Actions** 页，手动点一次 **每日更新公告并部署 / Run workflow**，等待它完成。
4. 站点地址：`https://<你的GitHub用户名>.github.io/astprism/`。

链接里保留了 `astprism`，不需要买域名；只要仓库和 GitHub 账号在，链接长期有效。  
也可以用 `deploy/publish.py` 一次完成建库、上传、设置 Pages（见下一节）。

### 方案 B：以后绑定 https://www.astprism.com

如果以后想要独立域名，可用 `astprism.com`（经 RDAP 查询在 2026-12-24 显示未注册；购买前请以注册商结果为准）。方案 A 不依赖它。

购买后：

1. 在 GitHub 仓库 **Settings → Pages → Custom domain** 填 `www.astprism.com` 并保存。
2. 在域名注册商处添加 DNS：
   - `www` → CNAME → `<你的GitHub用户名>.github.io`
   - 根域 `@` → A → `185.199.108.153`、`185.199.109.153`、`185.199.110.153`、`185.199.111.153`
   - 根域 `@` → AAAA → `2606:50c0:8000::153`、`2606:50c0:8001::153`、`2606:50c0:8002::153`、`2606:50c0:8003::153`
3. 等待 DNS 生效（几分钟到几十分钟），回到 Pages 设置点击 **Check again**，通过后勾选 **Enforce HTTPS**。

注意：

- 不要把 `www.astprism.com` 的 CNAME 文件提前写进站点；先配好 DNS，再在 Pages 设置里绑定，避免默认域名被强制跳到一个还没解析的地址。
- GitHub Pages 的证书签发和 DNS 生效有时需要几十分钟。
- 链接的长期性由 **GitHub 账号** 和 **域名续费** 共同决定；你可以在 README 里保留这条说明，并给域名开启自动续费。

### 用脚本一次发布（可选）

**最简单：双击发布（A+1）**

1. 先在 GitHub 建好 public 仓库 `astprism`（必须有这个仓库）。
2. 在项目目录双击 [publish-to-github.bat](publish-to-github.bat)。
3. 按提示输入 GitHub 用户名（`github.com/你的用户名` 里的那一段），再粘贴 GitHub 临时令牌，按回车。脚本会自动上传、设置 Pages、触发首次更新。
4. 等待 1–3 分钟，打开 `https://<你的GitHub用户名>.github.io/astprism/`。

令牌不要发到对话里，也不要在窗口关闭后继续保留；发布后到 GitHub 设置里撤销即可。脚本会先问 GitHub 用户名（`github.com/你的用户名` 里的那一段），再问令牌。

如果出现 `HTTP 401 Bad credentials`：说明 GitHub 拒绝了这个令牌。请重新生成一个 fine-grained token 并**完整复制**，确认 Repository access 选中了 `astprism`，权限包含 Contents、Workflows、Pages、Actions 的读写；或者用 classic token（勾选 `repo` + `workflow`）重试。

**或者手动执行命令：**


需要先设置一个 GitHub 个人访问令牌（**不要写进代码或提交到仓库**）：

```powershell
$env:GITHUB_TOKEN = "github_pat_xxxxxxxx"
python deploy/publish.py --repo astprism --owner <你的GitHub用户名>
```

脚本会：确认/创建仓库（`astprism`，默认 public）→ 上传全部项目文件 → 设置 Pages 为 GitHub Actions 构建 → 触发首次更新工作流，并打印站点地址。

如果运行时报 `HTTP 401 Bad credentials`，通常表示令牌无效、过期或复制不完整。请到 GitHub 重新生成一个 Fine-grained token，确认 Repository access 包含 `astprism`，权限包含 Contents、Workflows、Pages、Actions 的读写；重新运行脚本。也可以在 GitHub 用 classic token（勾选 `repo` 和 `workflow`）作为备用方案。

令牌权限：

- 经典令牌：`repo` + `workflow`（如需脚本自动建库还要能被授权建库）。
- 细粒度令牌：Contents（读写）、Workflows（读写）、Pages（读写）、Actions（读写）；自动建库还需 Administration（读写）。
- 用完后请在 GitHub 设置里撤销或轮换令牌。
- 如果你不想把令牌交给任何自动化，可以自己在 GitHub 网页上传本仓库，再手动运行 Actions。

> 如果访问 GitHub Pages 较慢，同一份 `web/` 静态文件也可以原样部署到 Cloudflare Pages、Netlify、Vercel 等；更新工作流和域名绑定方式类似。

---

## 更新机制

- 工作流：`.github/workflows/update.yml`
- 定时：`30 0 * * *`（UTC）= 北京时间 **08:30**；`0 5 * * *`（UTC）= 北京时间 **13:00**
- GitHub 的定时任务使用 UTC，且受平台排队影响，实际开始时间可能晚几分钟。
- 每次运行：
  1. 安装 `lxml`；
  2. 运行 `python -m collector.collect` 抓取列表和详情；
  3. 把数据提交回仓库（`data/` 与 `web/data/`）；
  4. 打包 `web/` 并部署到 GitHub Pages。
- 也可以在 **Actions → 每日更新公告并部署 → Run workflow** 手动触发。
- 由于每次都会写入 `meta.json` 的时间戳，仓库保持有提交活动，避免 GitHub 因 60 天无活动而停用定时工作流。

本地同样可以随时运行采集：

```powershell
python -m collector.collect
```

首次运行会抓取全部详情；之后只更新新公告，并复用已有详情缓存，通常几十秒完成。

## 采集器说明

- 配置文件：[sources/channels.json](sources/channels.json)（来自 Excel 的 38 个渠道）与 [sources/feeds.json](sources/feeds.json)（采集规则）。
- 详情整理代码：[collector/extract.py](collector/extract.py)；抓取和缓存：[collector/collect.py](collector/collect.py)。
- 数据缓存/归档：[data/store.json](data/store.json)。它同时是后续运行的缓存，删除后下次会全量重抓。
- 页面数据：`web/data/index.json`、`web/data/search.json`、`web/data/n/<id>.json`、`web/data/meta.json`。
- 关键信息是从公告原文中按规则抽取的（不是人工逐条录入）；抽取规则的版本号在 `collector/collect.py` 的 `EXTRACT_VERSION`。修改规则后递增版本号，下一次运行会自动从已保存的正文重新抽取，无需重抓。
- 公告详情正文只保存前 4000 字；关键字段来自同一段正文。PDF、图片型公告不会做 OCR。
- 采集器只收录发布日期在“当前年份 1 月 1 日 ~ 今天”的公告；往年的数据保留为归档。筛选规则主要排除拟聘公示、成绩、面试、体检、资格审查、准考证等非“岗位公告”条目。

### 当前自动监测的 26 个渠道

ch01、ch03、ch04、ch05、ch06、ch07、ch09、ch11、ch12、ch13、ch14、ch15、ch16、ch17、ch18、ch19、ch21、ch24、ch25、ch26、ch29、ch30、ch32、ch34、ch35、ch36。

### 仅直达的 12 个渠道

ch02、ch08、ch10、ch20、ch22、ch23、ch27、ch28、ch31、ch33、ch37、ch38。

这些页面通常是登录/脚本渲染的招聘系统，或需要人工处理，当前不抓取正文；站内仍提供官方入口。  
其中银行类的工行、农行、交行、招行、盛京银行、大连银行目前为直达；中行、建行、邮储、国开行、农发行、进出口银行已接入自动监测（个别源可能临时被 WAF 拦截，详情见下方“已知限制”）。

### 已知限制（诚实说明）

- 官方招聘站改版、反爬、登录、验证码都会让某个源暂时失败；首页“监测台”和“官方渠道”页会显示采集源状态，失败的源会保留上一次数据。
- 国家开发银行官网偶尔返回 HTTP 412；出现时使用 [sources/curated.json](sources/curated.json) 中人工核实的官方入口备份，列表恢复后自动合并去重。
- 部分国企/公众号公告的正文是图片或微信公众号文章，无法自动抽取文字条件；详情页会提示并保留原文链接。
- 少数公告是 PDF；详情页会显示 PDF 开头或链接，不做 PDF 文字抽取。
- 自动抽取的关键信息可能有遗漏或偏差；所有详情页和页脚都写明“以官方原文为准”。
- 本页面是非官方信息汇总，不提供报名、收费、代报等服务。

## 目录结构

```text
liaoning-jobs-monitor/
├─ .github/workflows/update.yml   每日更新 + Pages 部署
├─ collector/                     采集、解析、关键信息抽取
├─ sources/                       渠道、采集规则、人工备份
├─ data/store.json                采集缓存与归档（保留）
├─ web/                           静态站点（index.html / app.js / styles.css / data / assets）
├─ deploy/publish.py              一次性的 GitHub 发布脚本
├─ serve.py                       本地预览
├─ requirements.txt
└─ README.md
```

## 长期维护清单

1. 保持 GitHub 仓库为 public（免费 Pages 的要求），并在 Actions 页面确认定时运行正常。
2. 如果以后绑定了 astprism.com：给域名开启自动续费，确认 DNS 和 HTTPS 证书状态。
3. 定期查看“官方渠道”页面的源状态；源站改版时更新 `sources/feeds.json` 中的 URL 或筛选规则。
4. 新增年度专题链接（如国考 `kl2028`）时，采集器会自动读取国家公务员局专题页的 `hb01Id`，一般不用手改；银行年度网申地址会变，需要时更新 `feeds.json`。
5. 每年年初：页面默认显示“今年”，上一年数据自动进入归档；采集器会自动收新一年公告。
6. 备份 `data/store.json`（或整个仓库）；GitHub 网页端也提供代码下载。

## 数据与素材

- 渠道清单来自用户提供的《辽宁省招聘公告官方发布渠道汇总.xlsx》。
- 地图底图：阿里云 DataV.GeoAtlas（辽宁省地级市边界）。
- 站点为纯静态实现，不引入第三方字体、统计或 CDN 脚本；页面不收集个人信息。

## 许可证

代码用于本项目的个人/内部长期运行；第三方网站内容版权归原发布单位，本站仅做链接与摘要整理。
