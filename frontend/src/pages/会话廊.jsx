import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { 取, 递 } from "../api.js";

export default function 会话廊() {
  const [rows, setRows] = useState([]);
  const [外设号, set外设号] = useState("外设闪存");
  const [err, setErr] = useState("");
  const [参] = useSearchParams();
  const 钉 = 参.get("会话号") || "";
  const reload = () => 取("/会话廊").then(setRows);
  useEffect(() => { reload(); }, []);
  const 开 = () => {
    setErr("");
    递("/会话廊/开", { 外设号 })
      .then(reload)
      .catch((e) => { setErr(String(e.message || e)); reload(); });
  };
  const 关 = (会话号) => {
    setErr("");
    递("/会话廊/关", { 会话号 }).then(reload).catch((e) => setErr(String(e.message || e)));
  };
  return (
    <div>
      <h1 className="题">会话廊</h1>
      <p className="述">开会话占租约；同总线第二开应失败并记冲突。关闭须同票释租。</p>
      {err && <pre className="码">{err}</pre>}
      <div className="行">
        <input value={外设号} onChange={(e) => set外设号(e.target.value)} style={{ background: "#0d1b26", color: "#d8e8ef", border: "1px solid #1c3342", padding: "0.45rem 0.6rem" }} />
        <button className="主钮" onClick={开}>开会话</button>
        <button className="次" onClick={reload}>刷新</button>
      </div>
      <div className="表壳">
        <table className="表">
          <thead>
            <tr>
              <th>会话号</th>
              <th>外设号</th>
              <th>总线键</th>
              <th>租约号</th>
              <th>态</th>
              <th>开时</th>
              <th>关时</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.会话号} className={钉 === r.会话号 ? "行钉" : ""}>
                <td>{r.会话号}</td>
                <td>{r.外设号}</td>
                <td>{r.总线键}</td>
                <td>
                  {r.租约号 ? (
                    <Link className="号" to={`/租约簿?租约号=${encodeURIComponent(r.租约号)}`}>
                      {r.租约号}
                    </Link>
                  ) : ""}
                </td>
                <td>{r.态}</td>
                <td>{r.开时}</td>
                <td>{r.关时}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="行" style={{ marginTop: "0.8rem" }}>
        {rows.filter((r) => r.态 === "开").map((r) => (
          <button key={r.会话号} className="次" onClick={() => 关(r.会话号)}>关闭 {r.会话号}</button>
        ))}
      </div>
    </div>
  );
}
