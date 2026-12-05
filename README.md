# UI 还原度验收：采集 + 比对 + 交付文档

面向 iOS、Android、鸿蒙原生 App，也支持 Web/H5。先按设计实现，页面可运行后用独立流程采集、比对，再从 `review.json` 生成两份可校验的交付文档。

本仓库合并自两个只读来源：`yanfa-yanshou---UI`（采集与比对引擎）和 `UI-`（诚实度量与交付审计）。两个来源仓库只读，不在本仓库之外做任何修改。合并后的关键变化：每次比对都输出可测属性分母与覆盖率，交付文档只能由脚本生成、由校验器复核。

## 能力边界（先读）

- 检查范围逐条声明：只检查配置里点名的元素和属性，清单外不检查、不扣分。
- `coverage.rate` 才是整页口径；`complete_declared` 只表示"已声明的检查都测到了"。
- 真实样例 `examples/web-smoke` 是合成夹具：14 项声明 / 33 项可测 = **42.4%**，只证明流程可复现，不证明任何产品页的还原度。
- 检出率只验证过"8px 位移"一类；误报率、真实页面覆盖率、真机行为均未验证，文档里不得当作事实。

## 安装

Python 3.9+；Web 采集另需 Node 20+。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
npm run browser:install
```

Figma REST 使用本机环境变量 `FIGMA_TOKEN`（需要文件内容和评论读取权限）。也支持由 Figma MCP 导出统一快照。令牌、浏览器 storage state、设备会话和产物不提交 Git。

## 开工前：把实现规则装进研发仓库

```bash
python3 scripts/install_ui_skill.py --project "/研发仓库的绝对路径"
```

命令把 [ui-implementation](.agents/skills/ui-implementation/SKILL.md) 装到研发仓库的 `.agents/skills/`，并在根规则文件（`AGENTS.md` 或非空的 `AGENTS.override.md`）加入必读入口，保留原有规则。可重复运行；遇到不同的同名 Skill 或已编辑的安装区块时会停止，提示人工合并。

实现规则包含一条硬约束：**能用代码实现的都用代码实现**——布局、文字、基础图形、圆角、描边、阴影、渐变、图标和常规动效都用代码还原，文字不得转图；只有插画、照片、复杂纹理等代码无法忠实还原的视觉效果才使用切图，且必须注明来源节点和不能用代码实现的原因。禁止把整页设计裁成图片拼接成页面，或用整页截图充当页面背景/内容——这说明页面不是实现出来的，验收直接判不通过，视觉一致不能抵消。

## 一、采集与比对

在项目中复制 [原生配置](examples/native-review.json) 或 [Web 配置](examples/web-review.json) 为 `config/页面.local.json`，填入实际 Figma 链接和运行入口。原生示例是 Android Appium；iOS 需核对坐标单位后修改平台字段，鸿蒙优先按[统一快照规范](docs/接入与快照规范.md)接入。相对路径按配置文件所在目录解析。

```bash
.venv/bin/python scripts/yanfa_review.py check --config config/课程页.local.json
.venv/bin/python scripts/yanfa_review.py check --config config/课程页.local.json --xlsx
.venv/bin/python scripts/yanfa_review.py check --config config/课程页.local.json --previous outputs/上一轮/review.json
```

默认每轮创建独立目录。`--strict`：确认差异退出 1，执行错误退出 2，已声明范围未测全退出 3，否则退出 0。

工具先按唯一名称、key 或文字自动配对，输出 `suggested-mappings.json`；自动配对只算候选，需结合截图逐条确认并写回配置。确认后的映射与检查范围可复用。每条差异保留稳定 ID、设计值、实际值、差值、运行定位、设计链接和局部截图证据。

`review.json` 的 `coverage` 现在包含：

```json
{
  "checks": 14,
  "denominator": 33,
  "rate": "42.4%",
  "per_element": {"card": 16, "title": 17},
  "complete_declared": true
}
```

旧产物缺少分母时，先升级：

```bash
python3 scripts/upgrade_review.py --review 旧/review.json \
  --design 旧/design.snapshot.json --actual 旧/actual.snapshot.json \
  --out 旧/review.v2.json
```

## 二、生成与校验交付文档

```bash
python3 scripts/gen_deliverables.py \
  --review outputs/<轮次>-fixed/review.json \
  --design outputs/<轮次>-fixed/design.snapshot.json \
  --actual outputs/<轮次>-fixed/actual.snapshot.json \
  --before outputs/<轮次>-baseline/review.json \
  --after  outputs/<轮次>-fixed/review.json \
  --out outputs/<轮次>-docs

python3 scripts/verify_deliverables.py \
  --review outputs/<轮次>-fixed/review.json \
  --report-dir outputs/<轮次>-docs \
  --design outputs/<轮次>-fixed/design.snapshot.json \
  --actual outputs/<轮次>-fixed/actual.snapshot.json
```

产物：

```
outputs/<轮次>-docs/
  01-逐元素比对.md     逐条状态、差值、依据、证据
  02-修复记录.md       修复前后对照、复验结果、三图
  provenance.json      每行到 check.id 的映射
```

校验器会做七类检查：来源行与检查一一对应、每条 check 出现在文档一、通过/未测/未修复行数一致、覆盖率逐字复算、文档二修复行齐全、`resolved` 有正文体现、所有引用的图片真实存在。退出码非 0 时文档不得交付。完整规则见[证据规则](docs/01-证据规则.md)。

## 三、全链路自检

```bash
./scripts/selfcheck_deliverables.sh
```

五步：生成 → 校验正例 → 升级旧版 review 后再生成校验 → 删除数据行必须失败 → 虚报覆盖率、伪造证据路径必须失败。只有所有预期都成立，退出码才是 0。

## 四、判定与复验

- 用 logical_px 统一几何坐标；Figma 单位、截图像素、CSS px、dp/pt 必须明确换算，不能按机型猜。
- 分别比较位置、尺寸与可读样式。像素图用于辅助判断，不作通过门槛。
- Comment、Annotation、Measurement 都保留读取状态。未读完时保留候选；经项目明确确认的例外可带理由记录为 waived。
- 未读到的设计说明、不可见元素、原生树未提供的属性、裁切或范围外，都不记通过。
- 复验记录 `resolved / still_present / not_rechecked`；只有设计内容、设备环境、页面状态和检查规则一致才消除旧问题。
- 报告只对"已声明属性"下结论，不承诺通用还原度分数。

## 五、开发与验证

```bash
.venv/bin/python -m unittest discover -s tests -v
node --check scripts/capture-web.mjs
python3 scripts/check_docs.py
```

测试覆盖容差、歧义映射、状态漂移、缺失/裁切、跨轮复验、报告输出、Appium 协议模拟，以及分母计算、旧版升级、交付文档生成与三类篡改拦截。真实 Web 采集用 [浏览器冒烟脚本](scripts/smoke_web.py)。

流程、度量口径和卡点分类分别见：[流程](docs/04-流程.md)、[度量口径](docs/05-度量口径.md)、[文档一规范](docs/02-文档一-逐元素比对.md)、[文档二规范](docs/03-文档二-修复记录.md)、[核查报告](docs/00-核查报告.md)。

创建文件前读取[问题与报错日志](问题与报错日志.md)。核心文档达到 7,200 字符时蒸馏。
