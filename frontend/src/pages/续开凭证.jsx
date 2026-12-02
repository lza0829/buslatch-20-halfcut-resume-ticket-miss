import React, { useEffect, useState } from "react";
import { 取, 递 } from "../api.js";

/* 续开凭证核证控制台（任务 20）
 * 架构一条故事：授权唯一真相 = 独立表「续开凭证表」；
 * 租约簿.续开凭证 只是持证核销后写入的只读回执列，放行判定不读它；
 * 总线台不存凭证字段，占用态与凭证有无在同屏分列。
 * 本页只做手动刷新/操作，无定时器、无动画帧回写。
 */

function 灯({ 态 }) {
  const 占 = 态 === "占用";
  return (
    <span className={`灯 ${占 ? "灯占" : "灯闲"}`}>
      <i aria-hidden="true" />
      {态}
    </span>
  );
}

function 状态签({ 态 }) {
  const 红 = ["已废", "过期", "半写", "抽离"];
  const 绿 = ["有效待验", "有效"];
  const cls = 红.includes(态) ? "签红" : 绿.includes(态) ? "签绿" : "签灰";
  return <span className={`签 ${cls}`}>{态 || "—"}</span>;
}

function 票号({ v }) {
  return v ? <span className="票" title={v}>{v}</span> : <span className="空">（空）</span>;
}

function 步骤表({ 链 }) {
  if (!链) return null;
  const 步 = 链.步骤 || [];
  return (
    <ol className="步列">
      {步.map((s, i) => (
        <li key={i} className={s.ok ? "步项 步过" : "步项 步败"}>
          <span className="步勾" aria-hidden="true">{s.ok ? "✓" : "✕"}</span>
          <div className="步体">
            <b>{s.名}</b>
            {!s.ok && s.错码 ? <span className="码小">错码：{s.错码}</span> : null}
            {s.观测 && Object.keys(s.观测).length > 0 ? (
              <details className="步详">
                <summary>观测</summary>
                <pre className="码">{JSON.stringify(s.观测, null, 2)}</pre>
              </details>
            ) : null}
          </div>
        </li>
      ))}
    </ol>
  );
}

function 链面板({ 链果 }) {
  if (!链果) return null;
  if (链果.正袋 && 链果.负袋) {
    return (
      <div className="面板">
        <h2 className="题小">演示链 trace · 全部两袋（{链果.通过 ? "全绿" : "有失败"}）</h2>
        <div className="链两列">
          <div>
            <p className={链果.正袋.通过 ? "通" : "断"}>
              持票正袋 · {链果.正袋.路径键} · {链果.正袋.通过 ? "通过" : "失败"}
            </p>
            <步骤表 链={链果.正袋} />
          </div>
          <div>
            <p className={链果.负袋.通过 ? "通" : "断"}>
              抽证负袋 · {链果.负袋.路径键} · {链果.负袋.通过 ? "通过" : "失败"}
            </p>
            <步骤表 链={链果.负袋} />
          </div>
        </div>
      </div>
    );
  }
  return (
    <div className="面板">
      <h2 className="题小">
        演示链 trace · {链果.袋 || 链果.路径键}（{链果.通过 ? "通过" : "失败"}）
      </h2>
      <步骤表 链={链果} />
    </div>
  );
}

function 夹具面板({ 夹具果 }) {
  if (!夹具果) return null;
  const res = 夹具果.结果 || 夹具果;
  return (
    <div className="面板">
      <h2 className="题小">
        两袋夹具 · {res.通过数}/{res.案件数} 案通过 · 接口核对位：
        <span className={夹具果.核对位 ? "通" : "断"}>{String(夹具果.核对位)}</span>
      </h2>
      {Object.entries(res.袋 || {}).map(([袋名, 袋]) => (
        <div key={袋名} className="袋块">
          <p className="袋题">
            <b>{袋名}</b>
            <span className="号"> {袋.文件}</span>
            <span className="签 签灰">路径键 {袋.路径键}</span>
          </p>
          <div className="表壳">
            <table className="表">
              <thead>
                <tr><th>#</th><th>案件</th><th>场景</th><th>结果</th><th>原因 / 证据</th></tr>
              </thead>
              <tbody>
                {袋.案件.map((案, i) => (
                  <tr key={i} className={案.通过 ? "" : "行断"}>
                    <td>{i + 1}</td>
                    <td style={{ whiteSpace: "normal", minWidth: "16rem" }}>{案.名}</td>
                    <td><span className="票">{案.场景}</span></td>
                    <td>{案.通过
                      ? <span className="通">通过</span>
                      : <span className="断">失败</span>}</td>
                    <td style={{ whiteSpace: "normal", minWidth: "14rem" }}>
                      {案.原因 ? <span className="断">{案.原因}</span> : null}
                      <details>
                        <summary>证据</summary>
                        <pre className="码">{JSON.stringify(案.证据, null, 2)}</pre>
                      </details>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </div>
  );
}

export default function 页续开凭证() {
  const [现场, set现场] = useState(null);
  const [页错, set页错] = useState("");
  const [反馈, set反馈] = useState(null); // {ok, 标题, 错码, 文本}
  const [链果, set链果] = useState(null);
  const [夹具果, set夹具果] = useState(null);
  const [忙, set忙] = useState(false);
  const [表单, set表单] = useState({ 票号: "", 包键: "", 停点: "租约已落", 外设: "外设闪存" });

  const 刷新 = () =>
    取("/核证/续开凭证")
      .then(set现场)
      .catch((e) => set页错(String(e.message || e)));
  useEffect(() => { 刷新(); }, []);

  const 设 = (k) => (e) => set表单((f) => ({ ...f, [k]: e.target.value }));

  const 汇报 = (ok, 标题, extra = {}) =>
    set反馈({ ok, 标题, 错码: extra.错码 || "", 文本: extra.文本 || "" });

  // 统一动作包装：任何动作后刷新同屏；409 结构化错码点名展示。
  const 动作 = async (标题, path, body, { 成功标题 } = {}) => {
    set忙(true);
    set反馈(null);
    try {
      const r = await 递(path, body);
      汇报(true, 成功标题 || 标题, { 文本: typeof r === "object" ? JSON.stringify(r, null, 2).slice(0, 1200) : String(r) });
      return r;
    } catch (e) {
      汇报(false, `${标题}被拒`, { 错码: e.错码 || "", 文本: e.message || String(e) });
      return null;
    } finally {
      set忙(false);
      await 刷新();
    }
  };

  const 跑链 = async (键) => {
    set忙(true);
    set反馈(null);
    try {
      const r = await 递("/演示/续凭链", { 键 });
      set链果(r);
      set夹具果(null);
      汇报(r.通过 !== false, `演示链 ${键}`, {
        错码: r.通过 === false ? "链内有步骤未过" : "",
        文本: r.通过 === false ? "见下方 trace 失败步观测" : "链内步骤全部通过",
      });
    } catch (e) {
      汇报(false, `演示链 ${键} 异常`, { 错码: e.错码 || "", 文本: e.message || String(e) });
    } finally {
      set忙(false);
      await 刷新();
    }
  };

  const 跑夹具 = async () => {
    set忙(true);
    set反馈(null);
    try {
      const r = await 递("/演示/续凭夹具", {});
      set夹具果(r);
      set链果(null);
      const res = r.结果 || {};
      汇报(res.通过 !== false, `两袋夹具 ${res.通过数}/${res.案件数} 通过`, {
        文本: `接口核对位=${r.核对位}`,
      });
    } catch (e) {
      汇报(false, "夹具运行异常", { 错码: e.错码 || "", 文本: e.message || String(e) });
    } finally {
      set忙(false);
      await 刷新();
    }
  };

  const 复位 = () => 动作("复位", "/演示/复位", {}, { 成功标题: "已复位到四总线空水位（凭证/审计/包账清空）" });
  const 注入半截 = () =>
    动作("注入半截", "/演示/半截", { 总线键: "板甲:SPI0", 停点: 表单.停点 }, {
      成功标题: `已注入半截残局（停点：${表单.停点}），尚未回滚签票`,
    });
  const 拉起对账 = () =>
    动作("拉起对账/回滚收口", "/演示/对账", {}, { 成功标题: "拉起对账完成：残行收口并在回滚成功瞬间签续凭" });
  const 持证开 = () => {
    if (!表单.票号.trim()) {
      汇报(false, "持证首开需要凭证号", { 错码: "续开凭证空", 文本: "请从同屏表点「用此票」或粘贴 续凭- 凭证号" });
      return;
    }
    return 动作("持证首开", "/会话廊/开", { 外设号: 表单.外设, 续开凭证: 表单.票号.trim() }, {
      成功标题: "持证首开成功：占用绿与凭证栏同向，凭证已核销",
    });
  };
  const 无证开 = () =>
    动作("无证首开（负例）", "/会话廊/开", { 外设号: 表单.外设 }, {
      成功标题: "意外：无证开竟成功（应 fail-closed）",
    });
  const 抽证 = () =>
    动作("抽证 ticket-drain", "/续凭/抽证",
      表单.票号.trim() ? { 凭证号: 表单.票号.trim() } : { 总线键: "板甲:SPI0" },
      { 成功标题: "凭证行已抽除（物理删除），审计留抽证痕迹与废回回执" });
  const 作废 = () => {
    if (!表单.票号.trim()) {
      汇报(false, "作废需要凭证号", { 文本: "请填写 续凭- 凭证号" });
      return;
    }
    return 动作("作废凭证", "/续凭/作废", { 凭证号: 表单.票号.trim(), 理由: "页面手动作废" });
  };
  const 续跑 = () => {
    if (!表单.票号.trim()) {
      汇报(false, "续跑包需要凭证号", { 错码: "续开凭证空", 文本: "请填写 续凭- 凭证号" });
      return;
    }
    return 动作("续跑包", "/续凭/续跑", {
      凭证号: 表单.票号.trim(), 包键: 表单.包键.trim(), 外设号: 表单.外设,
    });
  };
  const 用票 = (号) => set表单((f) => ({ ...f, 票号: 号 }));

  const 现场列 = 现场 ? Object.values(现场.现场 || {}) : [];
  const 计数 = 现场?.计数 || {};
  const 凭证行 = 现场?.凭证 || [];
  const 审计行 = 现场?.审计 || [];
  const 包行 = 现场?.续跑包 || [];

  return (
    <div>
      <h1 className="题">续开凭证核证</h1>
      <p className="述">
        砍半回滚成功的同一事务留下三要素：<b>总线键 + 回滚世代 + 凭证号（前缀「续凭-」）</b>；
        其后首开必须持证，无凭证亮占用即错（统一错码「续开凭证空」）。
        授权唯一真相是独立表<b>续开凭证表</b>；租约簿「续开凭证」列只是核销后写入的<b>只读回执</b>，
        总线台不存凭证字段——全程一条故事，无双真相。抽证键 <span className="票">ticket-drain</span> 可单独重放。
      </p>

      {页错 && <pre className="码">{页错}</pre>}

      <div className="行">
        <button className="次" onClick={刷新} disabled={忙}>刷新同屏</button>
        <button className="次" onClick={复位} disabled={忙}>① 复位</button>
        <button className="主钮" onClick={() => 跑链("halfcut-rollback")} disabled={忙}>
          ② 跑持票正袋链 halfcut-rollback
        </button>
        <button className="主钮" onClick={() => 跑链("ticket-drain")} disabled={忙}>
          ③ 跑抽证负袋链 ticket-drain
        </button>
        <button className="次" onClick={() => 跑链("全部")} disabled={忙}>两袋全链</button>
        <button className="次" onClick={跑夹具} disabled={忙}>跑两袋十二案夹具</button>
        <button className="次" onClick={() => 跑链("ticket-drain")} disabled={忙}>重放 ticket-drain</button>
      </div>

      {反馈 && (
        <div className={`反馈 ${反馈.ok ? "反馈ok" : "反馈err"}`} role="status">
          <div className="反馈题">{反馈.ok ? "✓" : "✕"} {反馈.标题}</div>
          {!反馈.ok && 反馈.错码 ? <div className="反馈码">错码：{反馈.错码}</div> : null}
          {反馈.文本 ? <pre className="码小">{反馈.文本}</pre> : null}
        </div>
      )}

      <div className="格">
        <div className="格项"><b>{计数.凭证总数 ?? "—"}</b><span>凭证总数</span></div>
        <div className="格项"><b>{计数.有效 ?? "—"}</b><span>有效待验</span></div>
        <div className="格项"><b>{计数.已用 ?? "—"}</b><span>已核销首开</span></div>
        <div className="格项"><b>{计数.已废 ?? "—"}</b><span>已废</span></div>
        <div className="格项"><b>{计数.过期 ?? "—"}</b><span>过期</span></div>
        <div className="格项"><b>{计数.半写 ?? "—"}</b><span>半写</span></div>
        <div className="格项"><b>{计数.待续总线 ?? "—"}</b><span>待续总线</span></div>
        <div className="格项"><b>{计数.审计数 ?? "—"}</b><span>审计事件</span></div>
        <div className="格项"><b>{计数.占用总线 ?? "—"}</b><span>占用总线（同一计数源）</span></div>
        <div className="格项"><b>{计数.空闲总线 ?? "—"}</b><span>空闲总线</span></div>
      </div>

      <div className="面板">
        <h2 className="题小">总线 × 续开凭证 同屏（占用列与凭证列分列；水位仪表与核证同一计数源）</h2>
        <div className="表壳">
          <table className="表">
            <thead>
              <tr>
                <th>总线键</th>
                <th>占用列</th>
                <th>水位</th>
                <th>凭证有无</th>
                <th>续开凭证号</th>
                <th>凭证状态</th>
                <th>回滚世代</th>
                <th>核对位</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {现场列.map((x) => (
                <tr key={x.总线键} className={x.核对位 ? "" : "行断"}>
                  <td>{x.总线键}</td>
                  <td><灯 态={x.占用灯} /></td>
                  <td>{x.水位}</td>
                  <td>{x.凭证有无 ? <span className="通">有</span> : <span className="断">无</span>}</td>
                  <td><票号 v={x.凭证号} /></td>
                  <td><状态签 态={x.凭证状态} /></td>
                  <td><span className="票">{x.回滚世代 || "—"}</span></td>
                  <td>{x.核对位 ? <span className="通">通过</span> : <span className="断">断</span>}</td>
                  <td>
                    {x.凭证号 ? (
                      <button className="小钮" type="button" onClick={() => 用票(x.凭证号)}>用此票</button>
                    ) : <span className="空">—</span>}
                  </td>
                </tr>
              ))}
              {!现场列.length && (
                <tr><td colSpan={9} className="空">现场加载中…</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="面板">
        <h2 className="题小">手动操作台（每步落库即核；呼吸灯动画帧不入库）</h2>
        <div className="行">
          <label className="字段">
            停点
            <select className="输入" value={表单.停点} onChange={设("停点")}>
              <option value="租约已落">租约已落（残租约）</option>
              <option value="占用亮会话关">占用亮·会话关</option>
              <option value="会话开租约空">会话开·租约空</option>
            </select>
          </label>
          <label className="字段">
            外设
            <input className="输入" value={表单.外设} onChange={设("外设")} />
          </label>
          <label className="字段 字段宽">
            续开凭证号
            <input className="输入" placeholder="续凭-…（可点同屏「用此票」）" value={表单.票号} onChange={设("票号")} />
          </label>
          <label className="字段">
            续跑包键（可空）
            <input className="输入" placeholder="续包-…" value={表单.包键} onChange={设("包键")} />
          </label>
        </div>
        <div className="行">
          <button className="次" type="button" onClick={注入半截} disabled={忙}>注入半截</button>
          <button className="次" type="button" onClick={拉起对账} disabled={忙}>拉起对账·回滚留票</button>
          <button className="主钮" type="button" onClick={持证开} disabled={忙}>持证首开</button>
          <button className="次" type="button" onClick={无证开} disabled={忙}>无证首开（负例）</button>
          <button className="次" type="button" onClick={抽证} disabled={忙}>抽证</button>
          <button className="次" type="button" onClick={作废} disabled={忙}>作废</button>
          <button className="次" type="button" onClick={续跑} disabled={忙}>发续跑包</button>
        </div>
      </div>

      <链面板 链果={链果} />
      <夹具面板 夹具果={夹具果} />

      <div className="面板">
        <h2 className="题小">续开凭证表（独立载体 · 最近 {凭证行.length} 行）</h2>
        <div className="表壳 滚表">
          <table className="表">
            <thead>
              <tr>
                <th>凭证号</th><th>总线键</th><th>状态</th><th>路径键</th>
                <th>来源差异号</th><th>来源停点</th><th>签发时刻</th><th>核销时刻</th><th>作废回执号</th>
              </tr>
            </thead>
            <tbody>
              {凭证行.map((r) => (
                <tr key={r.编号}>
                  <td><span className="票">{r.凭证号 || "（空号·半写）"}</span></td>
                  <td>{r.总线键}</td>
                  <td><状态签 态={r.状态} /></td>
                  <td><span className="票">{r.路径键}</span></td>
                  <td><span className="票">{r.来源差异号 || "—"}</span></td>
                  <td>{r.来源停点 || "—"}</td>
                  <td>{r.签发时刻}</td>
                  <td>{r.核销时刻 || "—"}</td>
                  <td><span className="票">{r.作废回执号 || "—"}</span></td>
                </tr>
              ))}
              {!凭证行.length && <tr><td colSpan={9} className="空">凭证表为空（复位后或尚未回滚）</td></tr>}
            </tbody>
          </table>
        </div>
      </div>

      <div className="面板">
        <h2 className="题小">续跑包账（同包键重放；并发只许一种合法终态）</h2>
        <div className="表壳">
          <table className="表">
            <thead>
              <tr><th>包键</th><th>状态</th><th>总线键</th><th>凭证号</th><th>会话号</th><th>租约号</th><th>错码</th><th>记时</th></tr>
            </thead>
            <tbody>
              {包行.map((r) => (
                <tr key={r.包键} className={r.状态 === "拒绝" ? "行断" : ""}>
                  <td><span className="票">{r.包键}</span></td>
                  <td>{r.状态 === "胜出" ? <span className="通">胜出</span> : <span className="断">拒绝</span>}</td>
                  <td>{r.总线键}</td>
                  <td><span className="票">{r.凭证号}</span></td>
                  <td>{r.会话号 || "—"}</td>
                  <td>{r.租约号 || "—"}</td>
                  <td>{r.错码 || "—"}</td>
                  <td>{r.记时}</td>
                </tr>
              ))}
              {!包行.length && <tr><td colSpan={8} className="空">暂无续跑包</td></tr>}
            </tbody>
          </table>
        </div>
      </div>

      <div className="面板">
        <h2 className="题小">续凭审计（签发 / 拒开 / 抽证 / 错配点名 / 竞争留痕，最近 {审计行.length} 条）</h2>
        <div className="表壳 滚表">
          <table className="表">
            <thead>
              <tr><th>记时</th><th>事件</th><th>错码</th><th>凭证号</th><th>总线键</th><th>包键/回执</th><th>原因</th></tr>
            </thead>
            <tbody>
              {审计行.map((a) => (
                <tr key={a.事件号} className={a.事件.includes("拒") || a.事件.includes("失败") || a.事件.includes("点名") ? "行断" : ""}>
                  <td>{a.记时}</td>
                  <td style={{ whiteSpace: "normal", minWidth: "13rem" }}><b>{a.事件}</b></td>
                  <td>{a.错码 || "—"}</td>
                  <td><span className="票">{a.凭证号 || "—"}</span></td>
                  <td>{a.总线键 || "—"}</td>
                  <td><span className="票">{a.包键 || a.回执号 || "—"}</span></td>
                  <td style={{ whiteSpace: "normal", minWidth: "12rem" }}>{a.原因 || "—"}</td>
                </tr>
              ))}
              {!审计行.length && <tr><td colSpan={7} className="空">暂无审计</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
