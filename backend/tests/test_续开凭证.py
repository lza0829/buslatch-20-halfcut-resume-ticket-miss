"""任务 20：halfcut-resume-ticket-miss —— 续开凭证验收测试。

判定铁律：
  回滚成功须留下续开凭证（总线键、回滚世代、凭证号）；其后首开必须持证，
  无凭证亮占用即错。凭证载体为独立表「续开凭证表」，租约簿.续开凭证 只是
  只读回执列；抽证后再开必须整拒且占用灯验红；续凭- 与 废回- 号段隔离。
"""
import json
import os
import tempfile
import threading

import pytest

_TMP = tempfile.mkdtemp(prefix="buslatch-ticket20-")
os.environ.setdefault("数据目录", _TMP)
os.environ.setdefault(
    "预置目录", os.path.join(os.path.dirname(__file__), "..", "..", "fixtures")
)

from fastapi.testclient import TestClient  # noqa: E402

from app.db import 连接  # noqa: E402
from app.main import app  # noqa: E402
from app.modules import 续开凭证 as 续凭  # noqa: E402
from app.modules import 半截占线回滚 as 半截  # noqa: E402
from app.modules import 总线外设闩 as 主链  # noqa: E402

键 = "板甲:SPI0"
乙键 = "板乙:SPI0"
夹具目录 = os.environ["预置目录"]


@pytest.fixture()
def 客():
    with TestClient(app) as c:
        c.post("/演示/复位")
        yield c


def _库():
    return 连接()


def _回滚留票(c, 总线键: str = 键, 停点: str = "租约已落") -> str:
    """造半截 → 回滚收口（同事务签票）→ 提交，返回凭证号。"""
    半截.造半截(c, 总线键, 停点)
    r = 半截.回滚收口(c, 总线键, 来源停点=停点)
    c.commit()
    assert r["凭证"] and r["凭证"]["凭证号"].startswith("续凭-")
    return r["凭证"]["凭证号"]


# ---------------------------------------------------------------------------
# assert_回滚后必持证
# ---------------------------------------------------------------------------

def test_断言_回滚后必持证_缺票即红_三要素齐(客):
    c = _库()
    try:
        主链.演示复位(c)
        半截.造半截(c, 键, "租约已落")
        # 砍半在库但回滚尚未发生：没有凭证、没有签发审计，断言必须红
        with pytest.raises(AssertionError, match="assert_回滚后必持证失败"):
            续凭.assert_回滚后必持证(c, 键)

        票 = _回滚留票(c)
        证 = 续凭.assert_回滚后必持证(c, 键)
        assert 证["断言"] == "assert_回滚后必持证" and 证["通过"] is True
        e = 证["证据"][键]
        assert e["三要素齐"] is True
        assert e["凭证号"] == 票 and e["凭证号"].startswith("续凭-")
        assert e["回滚世代"].startswith("世代-")
    finally:
        c.close()


# ---------------------------------------------------------------------------
# 演示链与夹具文件
# ---------------------------------------------------------------------------

def test_演示链_全部两袋HTTP全绿_路径键分离(客):
    r = 客.post("/演示/续凭链", json={"键": "全部"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["通过"] is True
    assert d["正袋"]["路径键"] == "halfcut-rollback" and d["正袋"]["通过"] is True
    assert d["负袋"]["路径键"] == "ticket-drain" and d["负袋"]["通过"] is True
    assert all(s["ok"] for s in d["正袋"]["步骤"]), d["正袋"]["步骤"]
    assert all(s["ok"] for s in d["负袋"]["步骤"]), d["负袋"]["步骤"]

    r2 = 客.post("/演示/续凭链", json={"键": "ticket-drain"})
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["通过"] is True and d2["路径键"] == "ticket-drain"

    r3 = 客.post("/核证/续开凭证/重放", json={"键": "halfcut-rollback"})
    assert r3.status_code == 200 and r3.json()["通过"] is True


def test_夹具文件_路径键与案件数符合规格():
    规格 = [
        ("halfcut_ticket_hold.json", "halfcut-rollback", 8),
        ("halfcut_ticket_gone.json", "ticket-drain", 4),
    ]
    for 名, 路径键, 案数 in 规格:
        p = os.path.join(夹具目录, 名)
        assert os.path.exists(p), f"缺少夹具 {名}"
        data = json.loads(open(p, encoding="utf-8").read())
        assert data["路径键"] == 路径键
        assert len(data["cases"]) == 案数
        assert all(案.get("场景") for 案 in data["cases"])
        assert all(案.get("名") for 案 in data["cases"])


def test_HTTP_续凭夹具_十二案全过且核对位真(客):
    r = 客.post("/演示/续凭夹具")
    assert r.status_code == 200, r.text
    body = r.json()
    res = body["结果"]
    失败案 = [
        (袋名, 案["场景"], 案["原因"], str(案.get("证据"))[:300])
        for 袋名, 袋 in res["袋"].items() for 案 in 袋["案件"] if not 案["通过"]
    ]
    assert res["通过"] is True, 失败案
    assert res["案件数"] == 12 and res["通过数"] == 12
    assert body["核对位"] is True
    assert {袋["路径键"] for 袋 in res["袋"].values()} == {
        "halfcut-rollback", "ticket-drain"
    }


# ---------------------------------------------------------------------------
# 主判定：回滚后首开持证；抽证后验红
# ---------------------------------------------------------------------------

def test_HTTP_回滚留票_无证开409_抽证后再开整拒验红(客):
    assert 客.post(
        "/演示/半截", json={"总线键": 键, "停点": "租约已落"}
    ).status_code == 200
    对账 = 客.post("/演示/对账")
    assert 对账.status_code == 200, 对账.text
    条目 = [x for x in 对账.json()["处置"] if x["总线键"] == 键]
    assert 条目 and 条目[0]["凭证号"].startswith("续凭-")
    票 = 条目[0]["凭证号"]

    # 回滚已提交、票已留：不带凭证首开必须 409 + 规范错码
    r1 = 客.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r1.status_code == 409, r1.text
    b1 = r1.json()
    assert b1["ok"] is False and b1["错码"] == "续开凭证空"
    面 = {x["总线键"]: x for x in 客.get("/占用面").json()}[键]
    assert 面["占用灯"] == "空闲" and 面["核对位"] is True

    # 抽掉凭证载体行；抽证接口幂等，可单独重放
    rd = 客.post("/续凭/抽证", json={"凭证号": 票})
    assert rd.status_code == 200, rd.text
    assert rd.json()["抽除"] == 票
    rd2 = 客.post("/续凭/抽证", json={"凭证号": 票})
    assert rd2.status_code == 200 and rd2.json()["已不存在"] is True

    # 抽证后再开：整拒、占用不亮绿、同屏凭证有无=False/抽离
    r2 = 客.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r2.status_code == 409, r2.text
    assert r2.json()["错码"] == "续开凭证空"
    面2 = {x["总线键"]: x for x in 客.get("/占用面").json()}[键]
    assert 面2["占用灯"] == "空闲" and 面2["核对位"] is True

    现场 = 客.get("/核证/续开凭证", params={"键": 键}).json()
    assert 现场["现场"][键]["凭证有无"] is False
    assert 现场["现场"][键]["凭证状态"] == "抽离"
    assert any(a["事件"] == "抽证删除" for a in 现场["审计"])
    assert any("首开拒·无凭证" in a["事件"] for a in 现场["审计"])

    冲突 = 客.get("/冲突账").json()
    assert any(x["总线键"] == 键 and x["错码"] == "续开凭证空" for x in 冲突)


def test_HTTP_持证开正例_占用绿与凭证栏同向_租约列只读回执(客):
    客.post("/演示/半截", json={"总线键": 键, "停点": "租约已落"})
    对账 = 客.post("/演示/对账").json()
    票 = [x for x in 对账["处置"] if x["总线键"] == 键][0]["凭证号"]

    r = 客.post(
        "/会话廊/开",
        json={"外设号": "外设闪存", "续开凭证": 票, "幂等键": "续凭正例-001"},
    )
    assert r.status_code == 200, r.text
    开 = r.json()
    assert 开["续开凭证"] == 票

    租约 = {t["租约号"]: t for t in 客.get("/租约簿").json()}
    assert 租约[开["租约号"]]["续开凭证"] == 票  # 只读回执列贯通

    面 = {x["总线键"]: x for x in 客.get("/占用面").json()}[键]
    assert 面["占用灯"] == "占用" and 面["核对位"] is True
    assert 面["续开凭证号"] == 票 and 面["凭证状态"] == "已用"

    验 = 客.get("/总线验").json()
    assert 验["核对位"] is True
    屏 = 验["续开凭证"]["现场"][键]
    assert 屏["占用态"] == "占用" and 屏["占用灯"] == "占用"
    assert 屏["凭证有无"] is True and 屏["凭证状态"] == "已用"
    assert 验["续开凭证"]["计数"]["已用"] >= 1
    assert 验["续开凭证"]["计数"]["占用总线"] >= 1


def test_HTTP_跨席票据不得开他席_他席保持空闲(客):
    c = _库()
    try:
        主链.演示复位(c)
        票 = _回滚留票(c)  # 票属 板甲:SPI0
    finally:
        c.close()

    r = 客.post("/会话廊/开", json={"外设号": "外设乙闪", "续开凭证": 票})
    assert r.status_code == 409, r.text
    b = r.json()
    assert b["错码"] == "续开凭证空" and "跨席" in b["detail"]

    面 = {x["总线键"]: x for x in 客.get("/占用面").json()}
    assert 面[乙键]["占用灯"] == "空闲" and 面[乙键]["核对位"] is True
    assert 面[键]["占用灯"] == "空闲" and 面[键]["核对位"] is True


def test_正常开写路径_无回滚义务不查票_路径键分离(客):
    # 全新复位后的普通开写（normal-write）：无待续义务，不带票必须 200，
    # 且不产生任何凭证/签发审计——砍半路径与正常开写路径分键。
    r = 客.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r.status_code == 200, r.text
    assert r.json()["续开凭证"] == ""
    c = _库()
    try:
        assert c.execute("SELECT COUNT(*) FROM 续开凭证表").fetchone()[0] == 0
        assert c.execute(
            "SELECT COUNT(*) FROM 续凭审计 WHERE 事件='回滚签发续凭'"
        ).fetchone()[0] == 0
    finally:
        c.close()


# ---------------------------------------------------------------------------
# 续跑包：幂等重放 / 落后拒绝 / 真并发仲裁
# ---------------------------------------------------------------------------

def test_HTTP_续跑包_同包键重放_消费后新包整拒(客):
    c = _库()
    try:
        主链.演示复位(c)
        票 = _回滚留票(c)
    finally:
        c.close()

    r1 = 客.post("/续凭/续跑", json={"凭证号": 票, "包键": "续包-重放-001"})
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["续跑包状态"] == "胜出" and d1["租约号"] and d1["会话号"]

    r2 = 客.post("/续凭/续跑", json={"凭证号": 票, "包键": "续包-重放-001"})
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2.get("重放") is True and d2["租约号"] == d1["租约号"]

    r3 = 客.post("/续凭/续跑", json={"凭证号": 票, "包键": "续包-落后-002"})
    assert r3.status_code == 409, r3.text
    assert r3.json()["错码"] == "续开凭证空"

    包 = 客.get("/核证/续开凭证").json()["续跑包"]
    状态 = {x["包键"]: x["状态"] for x in 包}
    assert 状态["续包-重放-001"] == "胜出"
    assert 状态["续包-落后-002"] == "拒绝"


def test_并发_两续跑包同票几乎同时_只一种合法终态(客):
    c = _库()
    try:
        主链.演示复位(c)
        票 = _回滚留票(c)
    finally:
        c.close()

    结果 = []
    屏障 = threading.Barrier(2)

    def 跑(名: str) -> None:
        try:
            屏障.wait(timeout=10)
            r = 续凭.续跑包(
                凭证号=票, 包键=f"续包-race-{名}", 外设号="外设闪存"
            )
            结果.append((名, True, r.get("租约号", ""), ""))
        except Exception as e:  # 败方必须明确拒绝并带错码
            结果.append((名, False, "", getattr(e, "错码", "") or str(e)[:60]))

    t1 = threading.Thread(target=跑, args=("甲",))
    t2 = threading.Thread(target=跑, args=("乙",))
    t1.start(); t2.start(); t1.join(25); t2.join(25)
    assert len(结果) == 2, 结果
    胜 = [x for x in 结果 if x[1]]
    败 = [x for x in 结果 if not x[1]]
    assert len(胜) == 1, 结果
    assert len(败) == 1, 结果
    assert 败[0][3] in (续凭.错码_空, "总线已占用"), 结果

    c2 = _库()
    try:
        assert c2.execute(
            "SELECT COUNT(*) FROM 会话廊 WHERE 总线键=? AND 态='开'", (键,)
        ).fetchone()[0] == 1
        assert c2.execute(
            "SELECT COUNT(*) FROM 租约簿 WHERE 总线键=? AND 态='有效'", (键,)
        ).fetchone()[0] == 1
        assert 续凭.取凭证(c2, 票)["状态"] == "已用"
        assert 半截.核对位(c2) is True
        包态 = [
            r["状态"]
            for r in c2.execute(
                "SELECT 状态 FROM 续跑包账 WHERE 包键 LIKE '续包-race-%'"
            ).fetchall()
        ]
        assert 包态.count("胜出") == 1 and 包态.count("拒绝") == 1, 包态
        # 败方留冲突/审计痕迹
        痕 = c2.execute(
            "SELECT COUNT(*) FROM 冲突账 WHERE 总线键=? AND 错码 IN ('续开凭证空','总线已占用')",
            (键,),
        ).fetchone()[0]
        assert 痕 >= 1
    finally:
        c2.close()


# ---------------------------------------------------------------------------
# 号段隔离 / 巡检同屏契约
# ---------------------------------------------------------------------------

def test_续凭号与废回回执号段永不共用(客):
    assert 续凭.新凭证号().startswith("续凭-")
    assert 续凭.新回执号().startswith("废回-")
    assert not 续凭.新凭证号().startswith("废回-")

    c = _库()
    try:
        主链.演示复位(c)
        票1 = _回滚留票(c)
        续凭.作废凭证(c, 票1, "号段测试作废")
        c.commit()
        票2 = _回滚留票(c)          # 第二次砍半收口：票1被更替/已废，票2现行
        抽 = 续凭.抽证(c, 凭证号=票2)  # 抽证出 废回 回执
        c.commit()
        assert 抽["回执号"].startswith("废回-")

        票号 = [r["凭证号"] for r in c.execute("SELECT 凭证号 FROM 续开凭证表").fetchall()]
        assert 票1 in 票号 and 票1.startswith("续凭-")
        assert all(x.startswith("续凭-") for x in 票号)
        回执 = [
            r[0] for r in c.execute(
                "SELECT 作废回执号 FROM 续开凭证表 WHERE 作废回执号<>'' "
                "UNION ALL SELECT 回执号 FROM 续凭审计 WHERE 回执号<>''"
            ).fetchall()
        ]
        assert 回执 and all(x.startswith("废回-") for x in 回执)
    finally:
        c.close()


def test_巡检包保留桩矩阵并并入续凭同屏(客):
    r = 客.post("/核证/续开凭证/巡检", json={"touched": True})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["matrix"] == [i * i for i in range(12)]
    assert d["slots"] == [f"s-{i}" for i in range(16)]
    assert "续凭现场" in d and "计数" in d["续凭现场"]
    assert "现场" in d["续凭现场"]


def test_核证同屏_凭证与占用分列字段齐全(客):
    r = 客.get("/核证/续开凭证")
    assert r.status_code == 200
    d = r.json()
    assert d["kind"] == "resume-ticket" and d["nn"] == "20" and d["接写"] is True
    for 总线键 in (键, 乙键, "板甲:I2C1", "板甲:UART0"):
        格 = d["现场"][总线键]
        for 字段 in ("总线键", "占用态", "占用灯", "凭证有无", "凭证号",
                     "凭证状态", "回滚世代", "核对位", "问题"):
            assert 字段 in 格, (总线键, 字段)
    for 字段 in ("凭证总数", "有效", "已用", "已废", "过期", "半写",
                 "审计数", "待续总线", "占用总线", "空闲总线"):
        assert 字段 in d["计数"]
