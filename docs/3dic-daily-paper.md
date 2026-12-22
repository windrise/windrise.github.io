# 3DIC Daily Paper：启用和验收

新版只做一份中文 GitHub Issue 日报，按架构与系统、物理设计与 EDA、热/供电/力学、制造/封装/测试四类组织。不要求每天每类都有论文，不重复音频、脑图或泛 AI 推荐。过去的 Issue、笔记、音频、静态网页和数据都不删。[阅读日报](https://github.com/windrise/windrise.github.io/issues?q=is%3Aissue+in%3Atitle+%223DIC+Daily+Paper%22+sort%3Acreated-desc)。

## 先试阅读流程

1. 本分支的 PR 只跑无凭据单元测试，**不会发 Issue 或调用模型**。默认分支合并后原每日报告即被替换；无需维护两个定时器。其他旧周/月统计、引用更新和历史审批只处理旧阅读库，不选新论文；不要把旧 `paper-review` 标签到新日报。
2. Actions → **3DIC Daily Paper** → Run workflow → 分支 **main**，模式 **discover**。此模式只查询 arXiv 与 Crossref 的近期论文元数据、读取最近公开日报排重，无 GCP 账单。下载两天内的 `daily-3dic-candidates/candidates.json`。未入选排名不代表整库穷尽。
3. 配好下面的身份后，**review** 预览最多一次有偿调用，不发 Issue。`daily-3dic-review/digest.md` 是读者将看到的内容。`publish` 才把同一格式作为本日 Issue 发布。手动发布会重新检索和审阅；不是发布之前某次预览的快照。已发布过当天 Issue 就直接停止。零候选不会请求 Vertex，也不代表凭据已经验证。
4. 验收后在仓库 **Settings → Secrets and variables → Actions → Variables** 设置 **仓库变量** `DAILY_3DIC_ENABLED=true`。每天原来的 00:00 UTC（北京时间 08:00，GitHub 可能延迟）才会有偿审阅和发布；之前定时只打印暂停提示，不联网检索。设回 `false` 停付费审阅，或在 Actions 停用整个工作流。**不要**把此开关放在 environment：review 的资格检查发生在环境加载之前。

## Google Cloud 身份：首选 WIF，无需下载或上传 JSON

在 GitHub 仓库创建 environment **daily-paper-vertex**，限制 deployment branches 仅匹配 **main**；合并修改工作流的 PR 要先审查。云项目启用结算、Vertex AI API、IAM、IAM Credentials 和 Security Token Service API。组织政策、区域、模型资格和配额可能额外限制访问。请由 IAM 管理员执行配置：不要让日报权限本身能管理 IAM、创建密钥或更改账单。

单一云项目示例（已有 pool/provider/服务账号时先核对策略，不覆盖共享的 provider）。将 `PROJECT` 设为实际项目 ID；项目编号由命令获取；服务账号只用于日报。项目启用指定 API 可能需要管理员批准。

```bash
PROJECT='YOUR_PROJECT_ID'
NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
SA="daily-paper-vertex@${PROJECT}.iam.gserviceaccount.com"
POOL='gh-3dic'
PROVIDER='daily-paper'
gcloud services enable aiplatform.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com --project="$PROJECT"
gcloud iam service-accounts create daily-paper-vertex --project="$PROJECT" --display-name="3DIC Daily Paper inference"
gcloud iam roles create dailyPaperPredict --project="$PROJECT" --title="Daily Paper model inference" --permissions=aiplatform.endpoints.predict --stage=GA
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" --role="projects/$PROJECT/roles/dailyPaperPredict"
gcloud iam workload-identity-pools create "$POOL" --project="$PROJECT" --location=global --display-name="3DIC GitHub Actions"
gcloud iam workload-identity-pools providers create-oidc "$PROVIDER" --project="$PROJECT" --location=global --workload-identity-pool="$POOL" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id,attribute.repository_owner_id=assertion.repository_owner_id,attribute.ref=assertion.ref,attribute.workflow_ref=assertion.workflow_ref,attribute.event_name=assertion.event_name" \
  --attribute-condition="assertion.repository_owner_id=='23238740' && assertion.repository_id=='854412262' && assertion.ref=='refs/heads/main' && assertion.workflow_ref=='windrise/windrise.github.io/.github/workflows/daily-paper-update.yml@refs/heads/main' && (assertion.event_name=='schedule' || assertion.event_name=='workflow_dispatch')"
gcloud iam service-accounts add-iam-policy-binding "$SA" --project="$PROJECT" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUMBER/locations/global/workloadIdentityPools/$POOL/attribute.repository_id/854412262"
```

在 **daily-paper-vertex** 环境设以下 **Variables**（不是 Secrets）：`DAILY_3DIC_VERTEX_PROJECT`（项目 ID）、`DAILY_3DIC_SERVICE_ACCOUNT`（上述邮箱）、`DAILY_3DIC_WIF_PROVIDER`（`projects/项目编号/locations/global/workloadIdentityPools/gh-3dic/providers/daily-paper`）。`DAILY_3DIC_VERTEX_AUTH` 默认 `wif`。推荐专用 pool，只允许上述 provider，避免用其他 provider 签发带相同属性的身份。仓库/owner 改名、转移或工作流改名后，重新核对 claim；不要放开到任意仓库或 PR。发布 Issue 的 job 无 OIDC；模型 job 无 Issue 写权限；二者都不需要写仓库。Google 最小预测权限见[官方权限表](https://docs.cloud.google.com/gemini/platform/models/access-control)，身份配置见[部署流水线的 WIF](https://docs.cloud.google.com/iam/docs/workload-identity-federation-with-deployment-pipelines) 和[官方 GitHub Action](https://github.com/google-github-actions/auth)。

### 只能用现有服务账号 JSON 时

**不要把 JSON 发到聊天、Issue、PR、commit 或日志。** 先核对这是专用、最小权限的服务账号，不要复用有 Owner/Editor 权限的通用密钥。由自己在可信终端将文件直接传给已限制 main 的 GitHub **Environment secret**，不要在命令行传明文：

```bash
gh secret set DAILY_3DIC_VERTEX_JSON --repo windrise/windrise.github.io --env daily-paper-vertex < "/path/on/your/computer/to/key.json"
```

同一 environment 设置 `DAILY_3DIC_VERTEX_PROJECT` 和 `DAILY_3DIC_VERTEX_AUTH=json`。不需额外的 WIF 变量。工作流只在显式 json 模式读该 secret，经 Google 官方 auth Action 为临时 runner 配置凭据；不上传凭据文件、不打印 token、不保存到仓库。回到 WIF 后删除此环境 secret，并按原密钥使用情况安排撤销/轮换。这里不自动配置云端或 GitHub secrets。

### 模型、账单和故障

默认 `gemini-4-hydrogen`（11 月 12 日 GA，[Google 模型卡](https://docs.cloud.google.com/gemini/platform/models/gemini/4-hydrogen)；[选型表](https://docs.cloud.google.com/gemini/platform/models/gemini/choosing-a-model)列为公开访问）。截至 **2026-12-22**，更新的 [Gemini Helium](https://docs.cloud.google.com/gemini/platform/models/gemini/helium) 于 12 月 18 日 GA，但限部分地区的已验证企业客户。确认项目有资格后，把环境变量 `DAILY_3DIC_VERTEX_MODEL` 改为 `gemini-helium` 即可；模型名固定且可审计，不使用一个不透明的“latest”别名。服务走 `aiplatform.googleapis.com` 的 global Vertex 项目端点（不是 Gemini Developer API），每次最多 10 份公开题名/摘要、一次非流式请求、LOW 思考深度、4800 输出 token 上限；不传项目源码。用 Google Cloud 的配额和预算告警另行控量（预算告警不是硬上限）。
- 401/403：检查认证、预测权限、模型访问与环境限制；404：确认项目及 global 模型 ID。无其他模型/厂商自动兜底。
- 429/来源失败：不读取旧的 pending JSON；如一源失败而另一源有合格结果，摘要标明缺失来源；来源全部不可用、覆盖不全且无合格结果、模型输出无效等均使该运行失败，不会当成“今天没有论文”。
- 来源有上下限：仅取两库近 7 天、带有效日期和足够摘要的候选；预筛优先题名匹配且较新项目，不穷尽付费会议录或没有摘要的论文。元数据和翻译可能有误，原始论文链接可复核。交叉重复按 DOI、去版本 arXiv ID 和规范化题名合并；同 DOI 的新发版本默认不再推送。反查近 35 天本仓库 bot 的日报与旧审核 Issue（旧版按 arXiv ID）。
- 如需人工恢复，先检查是否已有本日 Issue，再手动 **review** 或 **publish**。接近午夜重跑时以北京时间当天为准。所有模式都不删除/关闭旧 Issue、改收藏或修改云资源。
