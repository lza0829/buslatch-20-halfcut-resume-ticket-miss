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

export default function 总线台() {
  const [rows, setRows] = useState([]);
  const [面, set面] = useState([]);
  const reload = () =>
    Promise.all([取("/总线台"), 取("/占用面")]).then(([a, b]) => {
      setRows(a);
      set面(b);
    });
  useEffect(() => {
    reload();
  }, []);

  const 面映射 = Object.fromEntries(面.map((x) => [x.总线键, x]));

  return (
    <div>
      <h1 className="题">总线台</h1>
      <p className="述">
        每条总线的协议、占用态与持有租约分列。占用绿必须能对上有效租约，
        租约号可回跳租约簿、会话廊，两边号须一致。
        「续开凭证」列只读展示回滚后留下的续凭号与状态，与占用列分列；核证与操作见
        <Link className="号" to="/续开凭证"> 续开凭证核证</Link>。
      </p>
      <div className="行">
        <button className="次" onClick={reload}>刷新</button>
        <Link className="次 链接钮" to="/续开凭证">续开凭证控制台 →</Link>
      </div>
      <div className="表壳">
        <table className="表">
          <thead>
            <tr>
              <th>总线键</th>
              <th>板号</th>
              <th>总线名</th>
              <th>协议</th>
              <th>占用列</th>
              <th>持有租约</th>
              <th>续开凭证（只读）</th>
              <th>核对位</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const 一 = 面映射[r.总线键];
              return (
                <tr key={r.总线键} className={一 && !一.核对位 ? "行断" : ""}>
                  <td>{r.总线键}</td>
                  <td>{r.板号}</td>
                  <td>{r.总线名}</td>
                  <td>{r.协议}</td>
                  <td><灯 态={一?.占用灯 ?? r.占用态} /></td>
                  <td>
                    {r.持有租约 ? (
                      <Link className="号" to={`/租约簿?租约号=${encodeURIComponent(r.持有租约)}`}>
                        {r.持有租约}
                      </Link>
                    ) : ""}
                  </td>
                  <td>
                    {一?.续开凭证号 ? (
                      <span title={`凭证状态：${一.凭证状态 || "—"}`}>
                        <span className="票">{一.续开凭证号}</span>
                        <span className={`签 ${["已废", "过期", "半写", "抽离"].includes(一.凭证状态) ? "签红" : ["有效待验", "有效"].includes(一.凭证状态) ? "签绿" : "签灰"}`}>
                          {一.凭证状态}
                        </span>
                      </span>
                    ) : (
                      <span className="空">—</span>
                    )}
                  </td>
                  <td className={一?.核对位 ? "通" : "断"}>
                    {一 ? (一.核对位 ? "通过" : "断") : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
