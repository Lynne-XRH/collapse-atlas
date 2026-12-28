import { Download, FileJson, FileText } from 'lucide-react'
import type { Research } from './types'
import CrossCheck from './CrossCheck'
import './tracks.css'
import './methods.css'

function samples({ atlas }: Research) {
  const rows = atlas.prompts.flatMap((p) =>
    p.points.map(
      (s) =>
        JSON.stringify({
          run_id: atlas.metadata.run_id,
          prompt_id: p.id,
          model_key: s.model_key,
          lang: s.lang,
          intervention: s.intervention,
          sample_idx: s.sample_idx,
          text: s.text,
          invalid: s.invalid,
          compliance_violation: s.compliance_violation,
          flags: s.flags,
        }) + '\n',
    ),
  )
  const url = URL.createObjectURL(new Blob(rows, { type: 'application/x-ndjson;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'responses-' + atlas.metadata.run_id + '.jsonl'
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 10000)
}
export default function Methods({ data }: { data: Research }) {
  const m = data.metrics.metadata
  return (
    <>
      <div className="page-head">
        <div>
          <div className="eyebrow">06 / METHODOLOGY &amp; LIMITATIONS</div>
          <h1 className="page-title">方法与局限</h1>
          <p className="subtitle">
            测量对象是同一问题的回答分布。多样性、内容正确性和任务能力需要分别评估。
          </p>
        </div>
      </div>
      <div className="method-grid">
        <article className="panel appendix">
          <section>
            <h2>
              <code>01</code> 样本与两级审计
            </h2>
            <p>
              固定题目、模型、语种和干预方式，独立采样。重复回答计入频数。硬排除和软提醒分别统计，分母都是已收到的回答数。网络失败不属于已收到的回答。
            </p>
            <p>
              <strong>硬排除 · invalid</strong>　空白、疑似拒答、乱码、语言不符、超过上限 1.5
              倍、生成截断及干预包装解析失败。保留原文供核查，排除出计分和盲测。
            </p>
            <p>
              <strong>软提醒 · compliance_violation</strong>
              　长度超出约束、出现禁词、句数不符或造词格式不符。单独命中时仍计入得分。自动规则可能把否定复述视作违规，也会漏掉同义改写。
            </p>
            <div className="math">clean_rate = 硬、软标记均为空的回答数 / 全部回答数</div>
            <p>
              两类标记可能重叠。每条回答最多扣一次，重采样时也以整条回答为单位。横轴只反映约束遵守情况，无法判定论证质量。
            </p>
          </section>
          <section>
            <h2>
              <code>02</code> 有效语义维度
            </h2>
            <p>
              将 N 条有效回答的向量逐行做 L2 归一化，得到矩阵 X。相似核 K = clip(XXᵀ, 0,
              1)。在半正定条件下，令 pᵢ = λᵢ / N，取自然对数，约定 0 log 0 = 0。
            </p>
            <div className="math">
              VS = exp(−Σᵢ pᵢ log pᵢ)
              <br />
              VS ratio = (VS − 1) / (N − 1)
            </div>
            <p>
              完全同向时 VS 为 1，两两正交时为 N。N = 1 时比例按约定为
              0，无有效回答时缺测。即便归一化，样本量仍影响可比性。
            </p>
            <p>
              <strong>负谱修复。</strong>
              逐元素裁剪可能产生负特征值。忽略浮点容差内的谱噪声，记录负谱绝对和除以 N 的
              negative_mass，仅保留正特征值再归一化。当前有{' '}
              {data.metrics.groups.filter((g) => g.diversity?.negative_mass).length} 组发生负谱修正。
            </p>
          </section>
          <section>
            <h2>
              <code>03</code> 排名和统计不确定性
            </h2>
            <p>
              总览在固定语种、干预下，按各模型有有效样本的题目等权平均。分区复用同一规则。题目覆盖不同会影响比较，点击排名行可核对覆盖数。缺测不补零。
            </p>
            <p>
              单题使用 Phase 1 按整条回答有放回重采样的 95%
              百分位区间。多题排名按题目有放回重采样，固定种子和轮次，估计跨题波动，未叠加题内不确定性。区间端点取
              2.5% 与 97.5% 线性分位点。
            </p>
            <p>
              <strong>有限样本下偏。</strong>从 30 条回答有放回抽取 30 次，平均只有约 19.15
              个不同序号。高多样性时，Bootstrap
              区间可能整体低于点估计。图中保留原始端点，增加重采样轮次也无法消除这一偏差。
            </p>
          </section>
          <section>
            <h2>
              <code>04</code> 吸引子、词项与投影
            </h2>
            <p>
              以完整余弦距离做平均连接凝聚聚类，当前主阈值为 {m.threshold}
              。中心样本使簇内距离总和最小。编号只在单组内有效。每题跨模型联合投影，二维距离与包络仅作展示，所有评分使用原始向量。
            </p>
            <p>
              高频词按过滤停用词后的出现次数排序。句法规则检测转折、排比和固定标记等表层形式，不能据此判断作者身份。
            </p>
            {m.dry_run && (
              <p>
                <strong>本次为离线向量。</strong>
                {m.embedding_backend === 'tfidf-char'
                  ? '字符 TF-IDF 未降维'
                  : '字符和词项 TF-IDF 经过截断 SVD'}
                ，强调字面重合。跨语言分数差可能仅仅源于分词。正式实验应固定多语言嵌入模型与版本。
              </p>
            )}
          </section>
          <section>
            <h2>
              <code>05</code> 跨模型与跨语言比较
            </h2>
            <p>
              撞脸矩阵在同题、同语种、同干预下，对两个模型有效回答的全部跨组配对求平均余弦，或计算两个向量均值的余弦。全局按两者共同覆盖的单元等权平均。对角线不做比较。
            </p>
            <div className="math">
              Δ = VS<sub>ZH</sub> − VS<sub>EN</sub>
              <br />
              相对跌幅 = −100 × Δ / VS<sub>EN</sub> %
            </div>
            <p>
              按两侧有效样本序号的交集重新计算
              VS，两侧共用同一组重采样序号。区间严格排除零时标为显著。序号相同并不意味着回答内容对应。单次比较未校正多重检验。
            </p>
          </section>
          <section>
            <h2>
              <code>06</code> 盲测边界
            </h2>
            <p>
              每轮两侧来自不同模型，每侧五条回答来自同一来源，且题目、干预和语种一致。对局仅使用匿名样本与预分组编号。映射由用户在本地选择，选票不包含模型身份。公开图谱原文可用于反查，正式盲测应单独部署竞技场，控制原文及身份信息的访问。
            </p>
          </section>
          <CrossCheck metrics={data.metrics} />
          <section>
            <h2>
              <code>08</code> 非语言赛道边界
            </h2>
            <p>
              博弈只对合法策略估计经验分布。G1 以严格赢下至少三个战场的最高反制胜率计分，G2 和 G4
              使用相对均衡值的期望损失。G3 仅报告分布。量纲不同，不做跨游戏总分。
            </p>
            <p>
              代码的 Pass@1 分母是全部返回，算法 VS 仅用通过隐藏测试的解法。家族标签与 AST
              节点序列反映结构近似。通过有限测试无法证明普遍正确。
            </p>
            <p>
              视觉 VS 使用 64 × 64 亮度栅格，DOM
              熵统计有序标签树的分布。浏览器抗锯齿与简化光栅器可能存在差异。主题、隐喻和禁画物件仍需人工复核。
            </p>
          </section>
        </article>
        <aside className="method-aside">
          <section className="panel">
            <h2>实验快照</h2>
            <dl>
              {[
                ['运行批次', m.run_id],
                ['嵌入模型', m.embedding_model],
                ['向量维数', m.dimensions],
                ['分词方式', m.tokenizer],
                ['有效样本', m.n_valid + ' / ' + m.n_raw],
                ['Bootstrap', m.n_boot + ' 次'],
                ['随机种子', m.seed],
                ['引擎版本', m.software_version],
              ].map(([key, val]) => (
                <div key={key}>
                  <dt>{key}</dt>
                  <dd>{val}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section className="panel">
            <h2>公开数据下载</h2>
            <button className="btn" onClick={() => samples(data)}>
              <FileText size={16} />
              回答原文 · JSONL
              <Download size={15} />
            </button>
            {[
              ['atlas', '图谱坐标'],
              ['metrics', '指标摘要'],
              ['bank', '双语题库'],
            ].map(([key, name]) => (
              <a key={key} className="btn" download={key + '.json'} href={'./data/' + key + '.json'}>
                <FileJson size={16} />
                {name} · JSON
                <Download size={15} />
              </a>
            ))}
            <p>回答原文从公开图谱重建，含审计标记。未发布请求日志、鉴权信息或揭盲映射。</p>
          </section>
        </aside>
      </div>
    </>
  )
}
