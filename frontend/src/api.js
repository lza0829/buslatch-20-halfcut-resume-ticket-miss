const 基 = "/api";

export async function 取(path) {
  const r = await fetch(基 + path);
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function 递(path, body) {
  const r = await fetch(基 + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body ?? {}),
  });
  const text = await r.text();
  if (!r.ok) {
    let 数据 = null;
    try {
      数据 = text ? JSON.parse(text) : null;
    } catch {
      数据 = null;
    }
    // 后端 409 统一回 {detail, ok:false, 错码}；把错码挂到 Error 上供页面点名。
    const e = new Error(数据?.detail || text || `请求失败（${r.status}）`);
    e.status = r.status;
    e.数据 = 数据;
    e.错码 = 数据?.错码 || "";
    throw e;
  }
  return text ? JSON.parse(text) : {};
}
