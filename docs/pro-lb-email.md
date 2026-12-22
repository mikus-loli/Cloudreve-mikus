# Pro 功能解锁：负载均衡策略、用户属性、回执/超配额邮件（pro-lb-email）

上游 4.20.0 前端仍有 4 处静态 Pro 门禁（点击弹 Pro 提示、属装饰性内容）：负载均衡存储策略、「用户」类型自定义属性、回执邮件模板、超配额邮件模板。本批次将其全部解锁为完整功能，含后端支撑与冒烟验证。

## 功能概览

| 门禁 | 解锁前 | 解锁后 |
| --- | --- | --- |
| 负载均衡策略 | 卡片 Pro 徽标、点击弹提示 | 策略向导/表单可编辑：名称 + 加权子策略（local/remote 等，不可嵌套 LB）；上传按权重随机分派到子策略 |
| 「用户」类型自定义属性 | 侧栏空白 | `UserPropsContent` 按属性类型分组渲染用户自定义属性 |
| 回执邮件模板 | Pro 提示 | `mail_receipt_template` 可编辑 + magicVars（订单/积分等） |
| 超配额邮件模板 | Pro 提示 | `mail_exceed_quota_template` 可编辑 + magicVars；上传后超用户组配额触发 |

## API 与语义

- **负载均衡策略**：子策略存于 `storage_policies.settings.load_balance_children`（`[{id, weight}]`，id 为数字策略 ID），不新增 ent 边——组 Upsert 零改动、免 codegen。创建/更新时 `validateLoadBalanceChildren` 校验：子 ID ≤0、不存在或嵌套 LB → `40001`。列表/详情 DTO 内嵌完整子策略（`children[]` 扁平：weight + 子策略字段），上传端可直接按 hashid 分派。
- **上传分派**：`ListResponse.StoragePolicy.type == "load_balance"` 时前端按权重随机选择子策略构造 Base uploader；children 为空或权重全 0 → `UnknownPolicyError`，兜底取最后一项。后端 `resolveLoadBalancePolicy` 在上传会话创建时同样解析 LB（`PrepareUpload` 经 `getPreferredPolicy` 取组默认，可为 LB）。
- **超配额邮件**：`CompleteUpload`/`CreateEntity` 在存储提交后触发 `notifyQuotaExceeded`（重新 Refresh 用户取最新 storage）；用户组 `max_storage > 0` 且 `user.Storage > max_storage` 时发送，去重键 `quota_exceed_notified_<uid>` 缓存 24h（MemoStore 持久化到 `data/cache_persist.bin`，重启恢复）。`exceed_tolerance_days`（默认 30）与模板来自 settings。
- **回执邮件**：`ConfirmOrder` 成功（mock 支付闭环）后发送，收件人为 `order.UserEmail`，否则用户邮箱；模板 `mail_receipt_template` + magicVars。
- **SMTP**：`EmailClient` 恒为 SMTP 池（无 dummy）——SMTP 未配置/不可达时首封 dial 失败 → recover → 10s 重置，日志出现 `Exception while sending email` / `Failed to send email`；两条邮件路径各自记录 Warning，不阻塞主流程。

## 实现清单

后端补丁 `cloudreve-4.20.0-pro-lb-email-backend.patch`（11 文件）：

- `inventory/setting.go`（exceed_tolerance_days 默认、回执/配额模板默认 + magicVars）、`inventory/types/types.go`（PolicyChildSetting）、`inventory/client.go`（启动播种三个新设置键）、`pkg/setting/provider.go`（getters）、`pkg/email/template.go`（NewReceiptEmail/NewQuotaEmail）、`pkg/filemanager/fs/dbfs/dbfs.go`（notifyQuotaExceeded）、`pkg/filemanager/fs/dbfs/upload.go`（CompleteUpload 钩子 + resolveLoadBalancePolicy）、`pkg/filemanager/manager/manager.go`（导出 NewQuotaEmail）、`routers/controllers/vas.go`（sendVasReceiptEmail）、`service/admin/policy.go`（validateLoadBalanceChildren）、`service/explorer/response.go`（BuildStoragePolicyWithChildren）。

前端补丁 `cloudreve-4.20.0-pro-lb-email-frontend.patch`（15 文件）：

- 新增 `FormSections/LoadBalanceSection.tsx`、`Wizards/LoadBalance/LoadBalanceWizard.tsx`、`Sidebar/CustomProps/UserPropsContent.tsx`、`Admin/StoragePolicy/ChildPolicyEditor.tsx`（共享子策略编辑器，规范化清理时从两处内联实现抽出）。
- 修改：`api/dashboard.ts`、`api/explorer.ts`（+LoadBalanceChild/children）、`StoragePolicySetting.tsx`（LB 门禁移除 + wizard）、`SelectProvider.tsx`（ProDialog 移除）、`StoragePolicyForm.tsx`、`CustomPropsItem.tsx`（case user）、`EmailTemplates.tsx`（回执/配额门禁移除 + magicVars）、`Uploader/core/index.ts`（LB 加权随机分派）。

## 构建与安装

同 [构建与开发](development.md)：两个补丁分别追加在 Dockerfile 前端/后端补丁循环末尾（前端在 lockfile 补丁之后安装）；本地构建按 `docs/development.md` 的命令。

## 验证记录（2026-12-23）

`scripts/smoke-lb-email.py`（BASE=`http://127.0.0.1:5215/api/v4`，admin 登录）覆盖 44 项断言，全部 PASS：

- LB 策略 CRUD：创建 A/B（local）+ LB（children weights 3/1）；坏 child（99999）→ `40001`；admin DTO 回环 `load_balance_children == [{id,3},{id,1}]`。
- 组默认策略 → LB：`/file` 列表 DTO `storage_policy.type == "load_balance"`，children 扁平（hashid + weight + type）。
- 上传：`PUT /file/upload`（policy_id=child hashid）→ session → POST 原始数据提交；超配额邮件标记出现（SMTP 不可达 → `Exception while sending email` 属预期路径）。
- 回执：VAS mock 订单支付成功 → 回执邮件标记。
- 去重：硬删后重传 → 12s 内无新超配额邮件标记。
- 注意：超配额邮件去重为每用户 24h 缓存（持久化到 `cache_persist.bin`）；重跑冒烟先删该文件再重启（脚本 docstring 已说明）。

## 已知限制与后续范围

- LB 分派为按上传加权随机，无会话亲和/失败转移（子策略驱动故障不自动切换其他子策略）。
- 回执邮件仅在 mock 支付 `ConfirmOrder` 闭环触发；真实支付网关、付费分享等仍见 [积分与 VAS](pro-vas.md)。
- 超配额邮件每用户 24h 去重一次；一次上传多个文件只发一封。
- LB 子策略不支持嵌套（不能是另一个 LB）。

## 回退

从 Dockerfile 两个循环移除 `cloudreve-4.20.0-pro-lb-email-{backend,frontend}.patch` 两项并重新构建；或用上一提交重建镜像。
