import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { 取, 递 } from "../api.js";

export default function 入口() {
  const [ov, setOv] = useState(null);
  const [err, setErr] = useState("");
  const reload = () => 取("/总览").then(setOv).catch((e) => setErr(String(e.message || e)));
  useEffect(() => { reload(); }, []);
  return (
    <div>
      <section className="入口英雄">
        <h1 className="巨">总线闩</h1>
        <p className="辅">先复位演示板卡与总线，再占 SPI0；同总线第二开应落冲突账；关闭会话后总线验应通过。</p>
      </section>
      <section className="入口英雄 续凭入口">
        <h2 className="巨 续凭题">砍半回滚 · 续开凭证（任务 20）</h2>
        <p className="辅">
          半截占线回滚成功的同一瞬间留下三要素：总线键、回滚世代、凭证号（前缀「续凭-」，与废回号段分开）。
          其后首开必须持证；抽掉凭证（ticket-drain）再开，无证须整拒并亮错码「续开凭证空」。
          授权唯一真相是独立表「续开凭证表」，租约簿续开凭证列仅为只读回执。
        </p>
        <div className="行 续凭入口行">
          <Link className="主钮 链接钮" to="/续开凭证">进入续开凭证核证控制台 →</Link>
          <Link className="次 链接钮" to="/总线验">总线验 · 凭证同屏</Link>
          <Link className="次 链接钮" to="/会话廊">会话廊 · 持证首开</Link>
        </div>
      </section>
      <h2 className="题">操作台</h2>
      <p className="述">演示按钮走主链：复位 → 占线 → 争线冲突 → 关释 → 核证。</p>
      {err && <pre className="码">{err}</pre>}
      <div className="行">
        <button className="次" onClick={() => 递("/演示/复位").then(reload).catch((e) => setErr(String(e.message || e)))}>演示复位</button>
        <button className="主钮" onClick={() => 递("/演示/占线").then(reload).catch((e) => setErr(String(e.message || e)))}>演示占线</button>
        <button className="次" onClick={reload}>刷新总览</button>
      </div>
      {ov && (
        <div className="格">
          {Object.entries(ov).map(([k, v]) => (
            <div className="格项" key={k}><b>{String(v)}</b><span>{k}</span></div>
          ))}
        </div>
      )}
    </div>
  );
}
