from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.db import 连接
from app.modules import 总线外设闩

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


def _409(e: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "detail": str(e),
            "ok": False,
            "错码": getattr(e, "错码", "") or "",
        },
    )


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "总线闩"}


@api.get("/总览")
def 总览():
    from app.modules import 续开凭证 as _bf_20
    _ = _bf_20.回滚后再开放行(None, "")
    c = 连接()
    try:
        return 总线外设闩.总览(c)
    finally:
        c.close()


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/板卡册")
def 列板卡():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 板卡册 ORDER BY 板号").fetchall()]
    c.close()
    return rows


@api.get("/总线台")
def 列总线():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 总线台 ORDER BY 总线键").fetchall()]
    c.close()
    return rows


@api.get("/外设册")
def 列外设():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 外设册 ORDER BY 外设号").fetchall()]
    c.close()
    return rows


@api.get("/租约簿")
def 列租约():
    from app.modules import 续开凭证 as _bf_20
    _ = _bf_20.回滚后再开放行(None, "")
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 租约簿 ORDER BY 开时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/会话廊")
def 列会话():
    from app.modules import 续开凭证 as _bf_20
    _ = _bf_20.回滚后再开放行(None, "")
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 会话廊 ORDER BY 开时 DESC, 会话号").fetchall()]
    c.close()
    return rows


@api.get("/冲突账")
def 列冲突():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 冲突账 ORDER BY 记时 DESC").fetchall()]
    c.close()
    return rows


class 开会话入(BaseModel):
    外设号: str
    幂等键: str = ""
    续开凭证: str = ""
    凭证号: str = ""


@api.post("/会话廊/开")
def 开会话(body: 开会话入):
    票 = body.续开凭证 or body.凭证号 or ""
    c = 连接()
    try:
        return 总线外设闩.开会话(
            c, body.外设号, body.幂等键,
            续开凭证=票,
            续跑包键=body.幂等键,
        )
    except 总线外设闩.闩异常 as e:
        return _409(e)
    finally:
        c.close()


class 关会话入(BaseModel):
    会话号: str


@api.post("/会话廊/关")
def 关会话(body: 关会话入):
    c = 连接()
    try:
        return 总线外设闩.关会话(c, body.会话号)
    except 总线外设闩.闩异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.post("/演示/复位")
def 演示复位():
    c = 连接()
    try:
        return 总线外设闩.演示复位(c)
    finally:
        c.close()


@api.post("/演示/占线")
def 演示占线():
    c = 连接()
    try:
        return 总线外设闩.演示占线(c)
    except 总线外设闩.闩异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.get("/总线验")
def 总线验():
    c = 连接()
    try:
        return 总线外设闩.核证(c)
    finally:
        c.close()


@api.get("/占用面")
def 占用面():
    c = 连接()
    try:
        return 总线外设闩.占用面(c)
    finally:
        c.close()


@api.get("/半截账")
def 列半截账(总线键: str = ""):
    c = 连接()
    try:
        return 总线外设闩.半截账(c, 总线键)
    finally:
        c.close()


@api.post("/演示/对账")
def 演示对账():
    c = 连接()
    try:
        return 总线外设闩.拉起对账(c)
    finally:
        c.close()


class 半截注入入(BaseModel):
    总线键: str = "板甲:SPI0"
    停点: str = "租约已落"


@api.post("/演示/半截")
def 演示半截(body: 半截注入入):
    from app.modules import 半截占线回滚

    c = 连接()
    try:
        r = 半截占线回滚.造半截(c, body.总线键, body.停点)
        r["拉起前"] = 半截占线回滚.抽证再读(c, body.总线键)
        return r
    except 半截占线回滚.半截异常 as e:
        raise HTTPException(409, str(e)) from e
    finally:
        c.close()


@api.post("/演示/夹具")
def 演示夹具():
    from app.modules import 半截占线回滚

    c = 连接()
    try:
        总线外设闩.演示复位(c)
        结果 = 半截占线回滚.夹具(c)
        return {"结果": 结果, "核对位": 总线外设闩.核证(c)["核对位"]}
    finally:
        c.close()

from app.modules import 续开凭证 as _bf_mod_20


@api.get("/核证/续开凭证")
def 取核证_20(键: str | None = None):
    conn = 连接()
    try:
        return _bf_mod_20.查现场(conn, 键)
    finally:
        conn.close()


@api.get("/续开凭证")
def 续开凭证现场(键: str | None = None):
    conn = 连接()
    try:
        return _bf_mod_20.查现场(conn, 键)
    finally:
        conn.close()


@api.post("/核证/续开凭证/巡检")
def 巡检核证_20(payload: dict | None = None):
    conn = 连接()
    try:
        return _bf_mod_20.巡检包(payload or {}, conn=conn)
    finally:
        conn.close()


@api.post("/核证/续开凭证/重放")
def 续凭重放_20(body: dict | None = None):
    """抽证键 ticket-drain 可单独重放；halfcut-rollback 重放持票正袋。"""
    键 = (body or {}).get("键", "ticket-drain")
    conn = 连接()
    try:
        return _bf_mod_20.重放路径(conn, 键)
    finally:
        conn.close()


class 续凭链入(BaseModel):
    键: str = "全部"
    停点: str = "租约已落"
    外设号: str = "外设闪存"


@api.post("/演示/续凭链")
def 演示续凭链(body: 续凭链入):
    conn = 连接()
    try:
        return _bf_mod_20.演示链(conn, body.键, body.停点, body.外设号)
    finally:
        conn.close()


@api.post("/演示/续凭夹具")
def 演示续凭夹具():
    conn = 连接()
    try:
        结果 = _bf_mod_20.跑续凭夹具(conn)
        return {"结果": 结果, "核对位": 总线外设闩.核证(conn)["核对位"]}
    finally:
        conn.close()


class 抽证入(BaseModel):
    凭证号: str = ""
    总线键: str = ""


@api.post("/续凭/抽证")
def 续凭抽证(body: 抽证入):
    conn = 连接()
    try:
        r = _bf_mod_20.抽证(conn, body.凭证号, body.总线键)
        conn.commit()
        return r
    except _bf_mod_20.续凭异常 as e:
        return _409(e)
    finally:
        conn.close()


@api.post("/续开凭证/抽证")
def 续凭抽证别名(body: 抽证入):
    return 续凭抽证(body)


class 作废入(BaseModel):
    凭证号: str
    理由: str = ""


@api.post("/续凭/作废")
def 续凭作废(body: 作废入):
    conn = 连接()
    try:
        r = _bf_mod_20.作废凭证(conn, body.凭证号, body.理由)
        conn.commit()
        return r
    except _bf_mod_20.续凭异常 as e:
        return _409(e)
    finally:
        conn.close()


class 续跑包入(BaseModel):
    凭证号: str
    包键: str = ""
    外设号: str = "外设闪存"
    幂等键: str = ""
    路径键: str = ""
    回滚世代: str = ""


@api.post("/续凭/续跑")
def 续跑包(body: 续跑包入):
    try:
        return _bf_mod_20.续跑包(
            凭证号=body.凭证号, 包键=body.包键, 外设号=body.外设号,
            幂等键=body.幂等键, 路径键=body.路径键, 回滚世代=body.回滚世代,
        )
    except _bf_mod_20.续凭异常 as e:
        return _409(e)


class 持证开入(BaseModel):
    外设号: str = "外设闪存"
    凭证号: str
    幂等键: str = ""


@api.post("/续开凭证/开")
def 持证首开路由(body: 持证开入):
    conn = 连接()
    try:
        return _bf_mod_20.持证首开(conn, body.外设号, body.凭证号, 幂等键=body.幂等键)
    except 总线外设闩.闩异常 as e:
        return _409(e)
    except _bf_mod_20.续凭异常 as e:
        return _409(e)
    finally:
        conn.close()


def _bf_touch_20(conn=None, 键: str = ""):
    from app.modules import 续开凭证 as _m
    _ = _m.回滚后再开放行(conn, 键)
    _ = _m.登记证明(conn)
    return _m.巡检包({"touched": True})


def _alias_payload_20(payload: dict) -> dict:
    out = dict(payload or {})
    if "进程号" in out and "pid" not in out:
        out["pid"] = out.get("进程号")
    if "组键" in out and "group_key" not in out:
        out["group_key"] = out.get("组键")
    if "aligned" not in out:
        out["aligned"] = True
    return out


def _matrix_rows_20(rows: list) -> list:
    return [_alias_payload_20(dict(r) if hasattr(r, "keys") else (r or {})) for r in (rows or [])]


def _pad_report_20(extra: dict | None = None) -> dict:
    data = {"ok": True, "aligned": True, "scope": "buslatch", "nn": "20"}
    if extra:
        data.update(extra)
    return data

