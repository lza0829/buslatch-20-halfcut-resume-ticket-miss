import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { 取, 递 } from "../api.js";

function 灯({ 态 }) {
  const 占 = 态 === "占用";
  return (
    <span className={`灯 ${占 ? "灯占" : "灯闲"}`}>
      <i aria-hidden="true" />
      {态}
    </span>
  );
}

export default function 半截验() {
  const [面, set面] = useState([]);
  const [账, set账] = useState([]);
  const [验, set验] = useState(null);
  const [匣, set匣] = useState(null);
  const [err, setErr] = useState("");

  const reload = () =>
    Promise.all([取("/占用面"), 取("/半截账"), 取("/总线验")])
      .then(([a, b, c]) => {
        set面(a);
        set账(b);
        set验(c);
      })
      .catch((e) => setErr(String(e.message || e)));

  useEffect(() => {
    reload();
  }, []);

  const 跑夹具 = () => {
    setErr("");
    递("/演示/夹具")
      .then((r) => {
        set匣(r.结果);
        return reload();
      })
      .catch((e) => setErr(String(e.message || e)));
  };

  return (
    <div>
      <h1 className="题">半截占线</h1>
      <p className="述">
        同票占线臂：占用宣称、租约、开会话与占线证同笔提交。抽证后再读占用面——
        占用灯、租约有无、会话态、核对位四列分开。砍半后拉起必须两侧同时空闲。
      </p>
      {err && <pre className="码">{err}</pre>}

      <div className="行">
        <button className="次" onClick={reload}>重新核证</button>
        <button className="主钮" onClick={跑夹具}>跑两匣夹具</button>
      </div>

      {验 && (
        <>
          <p className={验.核对位 ? "通" : "断"}>
            {验.核对位 ? "核对位通过" : "核对位失败"}
          </p>
          <div className="格">
            <div className="格项"><b>{验.占用总线数}</b><span>占用总线数</span></div>
            <div className="格项"><b>{验.开会话数}</b><span>开会话数</span></div>
            <div className="格项"><b>{验.有效租约数}</b><span>有效租约数</span></div>
            <div className="格项"><b>{验.半截数}</b><span>半截账</span></div>
          </div>
          {!!验.问题?.length && <pre className="码">{验.问题.join("\n")}</pre>}
        </>
      )}

      <h2 className="题">占用面 · 抽证后再读</h2>
      <div className="表壳">
        <table className="表">
          <thead>
            <tr>
              <th>总线键</th>
              <th>占用灯</th>
              <th>租约有无</th>
              <th>租约号</th>
              <th>会话态</th>
              <th>会话号</th>
              <th>核对位</th>
            </tr>
          </thead>
          <tbody>
            {面.map((x) => (
              <tr key={x.总线键} className={x.核对位 ? "" : "行断"}>
                <td>{x.总线键}</td>
                <td><灯 态={x.占用灯} /></td>
                <td>{x.租约有无}</td>
                <td>
                  {x.租约号 ? (
                    <Link className="号" to={`/租约簿?租约号=${encodeURIComponent(x.租约号)}`}>
                      {x.租约号}
                    </Link>
                  ) : ""}
                </td>
                <td>{x.会话态}</td>
                <td>
                  {x.会话号 ? (
                    <Link className="号" to={`/会话廊?会话号=${encodeURIComponent(x.会话号)}`}>
                      {x.会话号}
                    </Link>
                  ) : ""}
                </td>
                <td className={x.核对位 ? "通" : "断"}>{x.核对位 ? "通过" : "断"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2 className="题">半截账 · 差异键固定「半截占线」</h2>
      {!账.length ? (
        <p className="空">暂无残行</p>
      ) : (
        <div className="表壳">
          <table className="表">
            <thead>
              <tr>
                <th>差异键</th>
                <th>错码</th>
                <th>总线键</th>
                <th>明细</th>
                <th>处置</th>
                <th>记时</th>
              </tr>
            </thead>
            <tbody>
              {账.map((x) => (
                <tr key={x.差异号}>
                  <td className="差键">{x.差异键}</td>
                  <td className="差键">{x.错码}</td>
                  <td>{x.总线键}</td>
                  <td>{x.明细}</td>
                  <td>{x.处置}</td>
                  <td>{x.记时}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {匣 && (
        <>
          <h2 className="题">夹具四册分放</h2>
          {Object.entries(匣).map(([名, 列表]) => (
            <div key={名}>
              <h3 className="题小">{名}</h3>
              <div className="表壳">
                <table className="表">
                  <thead>
                    <tr>
                      <th>名</th>
                      <th>通过</th>
                      <th>停点</th>
                      <th>占用灯</th>
                      <th>会话态</th>
                      <th>租约号</th>
                      <th>会话号</th>
                      <th>差异键</th>
                    </tr>
                  </thead>
                  <tbody>
                    {列表.map((x, i) => (
                      <tr key={i}>
                        <td>{x.名}</td>
                        <td className={x.通过 ? "通" : "断"}>{x.通过 ? "齐" : "断"}</td>
                        <td>{x.停点 || "完整开"}</td>
                        <td>{x.再读?.占用灯}</td>
                        <td>{x.再读?.会话态}</td>
                        <td>{x.再读?.租约号 || x.租约号 || ""}</td>
                        <td>{x.再读?.会话号 || x.会话号 || ""}</td>
                        <td>{x.差异键 || ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </>
      )}
    </div>
  );
}
