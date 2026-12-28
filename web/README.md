# Collapse Atlas · Web

纯静态多页签应用，使用 Vite、React 与 TypeScript。无后端、无远端字体、无遥测。根路径和 GitHub Pages 仓库子路径均使用相对资源链接。支持纸白和深炭两种主题。

## 本地构建

在 `web/` 中使用 Node 22.13+，建议 Node 24。先安装依赖，然后选择需要的产物。Phase 1 的原始数据位于项目根目录的 `data/`，不应拷入前端源码。

```sh
npm ci
npm run build -- --run-id phase1
npm run preview
```

开发时使用 `npm run dev`。默认批次为 `phase1`。可在启动前设置环境变量 `RUN_ID` 选择其他批次，也可执行 `npm run data -- --run-id pilot` 单独准备数据。开发服务器和预览服务器只提供静态文件。浏览器需要通过 HTTP(S) 读取 JSON，直接双击 HTML 可能触发浏览器本地文件限制。

| 目标 | 命令 | 要发布的目录 |
|---|---|---|
| 研究图谱、盲测演示和方法附录 | `npm run build -- --run-id phase1` | `dist/` |
| 正式匿名盲测 | `npm run build:arena -- --run-id phase1` | `dist-arena/` |

将目标目录的**内容**放到 GitHub Pages 的发布根目录，使 `index.html` 与 `assets/`、`data/` 同级。只选一种产物。切换为正式盲测时使用干净的发布位置，避免旧图谱仍可访问。禁止发布项目根目录、`data/analysis/` 或 `web/` 源目录。构建不会连接、修改或发布到 GitHub。

完整站点的片段路由为 `#overview`、`#map`、`#hivemind`、`#scissors`、`#intervention`、`#game`、`#code`、`#svg`、`#arena` 和 `#methods`。单独盲测包忽略其他路由，只渲染竞技场。用 `npm run preview:arena` 在本机预览独立盲测包。

## 数据管线

使用已完成 `analyze` 和 `export-web` 的同一批次。遇到旧版数据缺少 `hivemind` 或两级审计时，先从项目根目录执行相应的两步。以下离线示例会重新生成分析和盲测编号。

```sh
collapse-atlas analyze --run-id phase1 --backend tfidf-svd --bootstrap 200 --seed 42
collapse-atlas export-web --run-id phase1 --projection auto
```

- 构建脚本只打开指定批次的 `arena.json`、`atlas.json`、`metrics.json`、语言题库 YAML 以及可选的 `tracks.json`、`crosscheck.json` 和 `crosscheck.demo.json`，不枚举私有分析目录。后三项按字段白名单并入公开的 `metrics.json`，盲测构建跳过全部研究数据。详见[第三阶段操作说明](../docs/phase3.md)。将题库的六个展示字段写入 `bank.json`，已采样题优先采用当次快照。
- `web/public/data/` 是生成目录，不放手工文件。完整构建写入四份 JSON，盲测构建只写入 `arena.json`。两个构建产物目录彼此独立。发布时按清单写入，禁止复制整个 `public/`。
- 指标仅保留公开字段，删除原始请求明细、样本文本副本、向量索引和缓存信息。回答原文通过图谱提供，方法页支持导出带审计标签的公开 JSONL。公开前仍需人工复核正文中的个人信息或自报模型名。
- 语言题库共 24 题，其他三赛道各 4 题。未采样的题在选择器中禁用，未测量的分区显示空态。没有同语种、同题、同干预的配对时不补值。
- 直接进入 `#arena` 只请求匿名包。完整研究包中另有图谱，可通过原文反查。**正式盲测只发布 `dist-arena/`，且在收票完成前不要公开对应图谱。**

## 五轮盲测与选票

导出器将匿名 ID 随机分配到同源五条一组的对决。每轮双方来源不同，题号、语种和干预相同。重复原文按实际出现的次数参与抽样。每轮优先从本轮题目循环尚未使用的题中随机抽取，题目耗尽后重新开始，五轮内样本编号不复用。若当前语种凑不足五轮，会明确提示。只有旧版平铺池时请重新执行 `export-web`。

本地演示可选择“导入揭盲表”，在本机手动选择 `data/analysis/<run_id>/arena-key-<bundle_id>.json`。程序校验批次、候选、题目、语种、来源一致性和每侧分组。读入内容只留在内存中，投票后才显示本轮身份。未导入时完成五轮后可导出匿名 JSON。切换页面或刷新前请保存选票。

```text
{schema_version: 1, bundle_id: string,
 votes: [{round: 1..5, prompt_id: string, lang: "zh"|"en",
          left: string[5], right: string[5], choice: "left"|"right", prior_reveal: boolean}]}
```

离线统计时按批次匹配答案表，核对每轮两组编号与原始配对，允许左右互换。将所选侧记为一票，不把五个样本记为五张票。有先前揭盲的轮次标记为 `prior_reveal=true`，应与全盲结果分开解释。静态站不收集设备身份，无法验证是否为独立参与者或防止反复提交。战报中的去重计数仅比较完整原文是否相同。

## 验证

```sh
npm run typecheck
npm test
npm run build:arena
npm run build
npm run audit:dist
npm run audit:dist -- --arena-only
npm run test:browser -- --shots
npm run test:browser -- --arena-only
```

浏览器验收针对内置 `phase1` 合成基准。使用 Playwright Core 驱动本机 Chrome，可用 `CHROME_PATH` 指向其他 Chromium 可执行文件。自动化从构建目录拦截并提供子路径资源，拒绝外站请求。`--shots` 保存页面截图，`ATLAS_SCREENSHOTS` 可指定输出目录。完整验收前还应运行 `collapse-atlas synthetic-tracks --run-id phase1` 并生成同批次向量对照。详见 [Phase 3 验收](../docs/verification-phase3.md)与[原有站点验收](../docs/verification-phase2.md)。
