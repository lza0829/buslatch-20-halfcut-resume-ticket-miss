import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { 取 } from "../api.js";

export default function 租约簿() {
  const [rows, setRows] = useState([]);
  const [参] = useSearchParams();
  const 钉 = 参.get("租约号") || "";
  useEffect(() => {
    取("/租约簿").then(setRows);
  }, []);
  return (
    <div>
      <h1 className="题">租约簿</h1>
      <p className="述">每条占用总线的有效租约。租约号可回跳会话廊，两边号必须一致。</p>
      <div className="表壳">
        <table className="表">
          <thead>
            <tr>
              <th>租约号</th>
              <th>总线键</th>
              <th>持有会话</th>
              <th>世代</th>
              <th>态</th>
              <th>开时</th>
              <th>释时</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.租约号} className={钉 === r.租约号 ? "行钉" : ""}>
                <td>{r.租约号}</td>
                <td>{r.总线键}</td>
                <td>
                  {r.持有会话 ? (
                    <Link className="号" to={`/会话廊?会话号=${encodeURIComponent(r.持有会话)}`}>
                      {r.持有会话}
                    </Link>
                  ) : ""}
                </td>
                <td>{r.世代}</td>
                <td>{r.态}</td>
                <td>{r.开时}</td>
                <td>{r.释时}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
