import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { 取 } from "../api.js";

function 灯({ 态 }) {
  const 占 = 态 === "占用";
  return (
    <span className={`灯 ${占 ? "灯占" : "灯闲"}`}>
      <i aria-hidden="true" />
      {态}
    </span>
  );
}

export default function 总线验() {
  const [v, setV] = useState(null);
  const reload = () => 取("/总线验").then(setV);
  useEffect(() => { reload(); }, []);

  const 续 = v?.续开凭证 || null;
  const 计数 = 续?.计数 || {};
  const 现场列 = 续 ? Object.values(续.现场 || {}) : [];

  return (
    <div>
      <h1 className="题">总线验</h1>
      <p className="述">
        占用态、开会话、有效租约三方同票；回滚后还须同屏核证续开凭证有无。
        核对位失败则列问题。续凭明细与操作见
        <Link className="号" to="/续开凭证"> 续开凭证核证</Link>。
      </p>
      <div className="行">
        <button className="次" onClick={reload}>重新核证</button>
        <Link className="次 链接钮" to="/续开凭证">续开凭证控制台 →</Link>
      </div>
      {v && (
        <>
          <p className={v.核对位 ? "通" : "断"}>{v.核对位 ? "核对位通过" : "核对位失败"}</p>
          <div className="格">
            <div className="格项"><b>{v.占用总线数}</b><span>占用总线数</span></div>
            <div className="格项"><b>{v.开会话数}</b><span>开会话数</span></div>
            <div className="格项"><b>{v.有效租约数}</b><span>有效租约数</span></div>
            <div className="格项"><b>{计数.凭证总数 ?? 0}</b><span>续开凭证总数</span></div>
            <div className="格项"><b>{计数.有效 ?? 0}</b><span>有效待验凭证</span></div>
            <div className="格项"><b>{计数.已用 ?? 0}</b><span>已核销</span></div>
            <div className="格项"><b>{计数.待续总线 ?? 0}</b><span>待续总线</span></div>
            <div className="格项"><b>{计数.审计数 ?? 0}</b><span>续凭审计</span></div>
          </div>
          {!!v.问题?.length && <pre className="码">{v.问题.join("\n")}</pre>}

          <h2 className="题小">核证同屏：总线键 · 占用态 · 续开凭证（同轮核对，分列展示）</h2>
          <div className="表壳">
            <table className="表">
              <thead>
                <tr>
                  <th>总线键</th>
                  <th>占用态</th>
                  <th>水位</th>
                  <th>凭证有无</th>
                  <th>凭证号</th>
                  <th>凭证状态</th>
                  <th>回滚世代</th>
                  <th>核对位</th>
                </tr>
              </thead>
              <tbody>
                {现场列.map((x) => (
                  <tr key={x.总线键} className={x.核对位 ? "" : "行断"}>
                    <td>{x.总线键}</td>
                    <td><灯 态={x.占用灯} /></td>
                    <td>{x.水位}</td>
                    <td>{x.凭证有无 ? <span className="通">有</span> : <span className="断">无</span>}</td>
                    <td>{x.凭证号 ? <span className="票">{x.凭证号}</span> : <span className="空">（空）</span>}</td>
                    <td>
                      <span className={`签 ${["已废", "过期", "半写", "抽离"].includes(x.凭证状态) ? "签红" : ["有效待验", "有效"].includes(x.凭证状态) ? "签绿" : "签灰"}`}>
                        {x.凭证状态 || "—"}
                      </span>
                    </td>
                    <td><span className="票">{x.回滚世代 || "—"}</span></td>
                    <td className={x.核对位 ? "通" : "断"}>{x.核对位 ? "通过" : "断"}</td>
                  </tr>
                ))}
                {!现场列.length && (
                  <tr><td colSpan={8} className="空">续开凭证同屏数据加载中…</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
