"""半截占线回滚：同票占线臂 + 拉起对账。

断言只盯语义面：占用灯、会话态、租约号、核对位、差异键。
动画帧（呼吸灯）禁入库；完整开与砍半分匣断言；抽证负例只看占用灯与会话宣称。
"""
import os
import tempfile

import pytest


_TMP = tempfile.mkdtemp(prefix="buslatch-halfcut-")
os.environ.setdefault("数据目录", _TMP)
os.environ.setdefault(
    "预置目录", os.path.join(os.path.dirname(__file__), "..", "..", "fixtures")
)

from fastapi.testclient import TestClient  

from app.db import 连接  
from app.main import app  
from app.modules import 半截占线回滚 as 半截  
from app.modules import 总线外设闩 as 主链  


@pytest.fixture()
def 客():
    with TestClient(app) as c:
        c.post("/演示/复位")
        yield c


def _库():
    return 连接()


def _空水位(键: str) -> None:
    c = _库()
    try:
        再 = 半截.抽证再读(c, 键)
        assert 再["占用灯"] == "空闲", 再
        assert 再["租约有无"] == "无", 再
        assert 再["会话态"] in ("无", "关", "无行"), 再
        assert 再["核对位"] is True, 再
    finally:
        c.close()




def test_完整开_租约号与会话号同屏且占用面分开交回(客):
    r = 客.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r.status_code == 200, r.text
    开 = r.json()
    assert 开["租约号"] and 开["会话号"]

    占用面 = {x["总线键"]: x for x in 客.get("/占用面").json()}
    面 = 占用面["板甲:SPI0"]
    
    assert 面["占用灯"] == "占用"
    assert 面["租约有无"] == "有"
    assert 面["会话态"] == "开"
    assert 面["核对位"] is True
    
    assert 面["租约号"] == 开["租约号"]
    assert 面["会话号"] == 开["会话号"]

    会话 = {s["会话号"]: s for s in 客.get("/会话廊").json()}
    租约 = {t["租约号"]: t for t in 客.get("/租约簿").json()}
    assert 会话[开["会话号"]]["租约号"] == 开["租约号"]
    assert 租约[开["租约号"]]["持有会话"] == 开["会话号"]

    总线 = {b["总线键"]: b for b in 客.get("/总线台").json()}["板甲:SPI0"]
    assert 总线["占用态"] == "占用"
    assert 总线["持有租约"] == 开["租约号"]

    assert 客.get("/总线验").json()["核对位"] is True


def test_完整占用再开_整拒且冲突账落败方(客):
    r = 客.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r.status_code == 200
    胜 = r.json()["租约号"]
    r2 = 客.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r2.status_code == 409
    冲突 = 客.get("/冲突账").json()
    assert len(冲突) == 1
    assert 冲突[0]["胜出租约"] == 胜
    
    assert 客.get("/总线验").json()["核对位"] is True




def test_抽证再读_占用灯与会话宣称两列分开(客):
    开 = 客.post("/会话廊/开", json={"外设号": "外设闪存"}).json()
    c = _库()
    try:
        面 = 半截.抽证再读(c, "板甲:SPI0")
    finally:
        c.close()
    assert 面["占用灯"] == "占用"
    assert 面["会话态"] == "开"
    assert 面["租约有无"] == "有"
    assert 面["核对位"] is True
    assert 面["租约号"] == 开["租约号"]




@pytest.mark.parametrize("停点", ["租约已落", "占用亮会话关", "会话开租约空"])
def test_砍半重启_两侧同时空闲且差异键固定(客, 停点):
    c = _库()
    try:
        主链.演示复位(c)
        半截.造半截(c, "板甲:SPI0", 停点)
        前 = 半截.抽证再读(c, "板甲:SPI0")
        
        assert 前["核对位"] is False, 前
        对账 = 半截.拉起对账(c)
        assert 对账["核对位"] is True
        后 = 半截.抽证再读(c, "板甲:SPI0")
        账 = 半截._半截账(c, "板甲:SPI0")
    finally:
        c.close()

    assert 后["占用灯"] == "空闲"
    assert 后["会话态"] in ("无", "关", "无行")
    assert 后["租约有无"] == "无"
    assert 后["核对位"] is True
    
    assert 账, "残行须落半截账"
    assert all(x["差异键"] == "半截占线" for x in 账)
    assert all(x["错码"] == "半截占线" for x in 账)
    assert 对账["半截数"] >= 1

    
    面 = {x["总线键"]: x for x in 客.get("/占用面").json()}
    assert 面["板甲:SPI0"]["占用灯"] == "空闲"
    assert 面["板甲:SPI0"]["会话态"] in ("无", "关", "无行")
    assert 客.get("/总线验").json()["核对位"] is True


def test_半截拉起_残行重启后不得冒充已占(客):
    
    c = _库()
    try:
        主链.演示复位(c)
        半截.造半截(c, "板甲:SPI0", "占用亮会话关")
    finally:
        c.close()

    with TestClient(app) as 新客:
        v = 新客.get("/总线验").json()
        assert v["核对位"] is True
        面 = {x["总线键"]: x for x in 新客.get("/占用面").json()}["板甲:SPI0"]
        assert 面["占用灯"] == "空闲"
        assert 面["会话态"] in ("无", "关", "无行")
        账 = 新客.get("/半截账").json()
        assert any(x["总线键"] == "板甲:SPI0" and x["差异键"] == "半截占线" for x in 账)




@pytest.mark.parametrize("停点", ["租约后停", "会话后停", "占用后停"])
def test_提交中途失败_回滚到空闲水位(客, 停点):
    c = _库()
    try:
        主链.演示复位(c)
        with pytest.raises(半截.半截异常):
            半截.占线(c, "外设闪存", 故障注入=停点)
        再 = 半截.抽证再读(c, "板甲:SPI0")
        assert 再["占用灯"] == "空闲"
        assert 再["租约有无"] == "无"
        assert 再["会话态"] in ("无", "关", "无行")
        assert 再["核对位"] is True
        
        assert c.execute(
            "SELECT COUNT(*) FROM 租约簿 WHERE 总线键='板甲:SPI0' AND 态='有效'"
        ).fetchone()[0] == 0
        assert c.execute(
            "SELECT COUNT(*) FROM 会话廊 WHERE 总线键='板甲:SPI0' AND 态='开'"
        ).fetchone()[0] == 0
    finally:
        c.close()


def test_半截残局再开_同票重收口而非假亮(客):
    c = _库()
    try:
        主链.演示复位(c)
        半截.造半截(c, "板甲:SPI0", "占用亮会话关")
    finally:
        c.close()

    r = 客.post("/会话廊/开", json={"外设号": "外设闪存"})
    assert r.status_code == 200, r.text
    开 = r.json()
    面 = {x["总线键"]: x for x in 客.get("/占用面").json()}["板甲:SPI0"]
    assert 面["核对位"] is True
    assert 面["占用灯"] == "占用"
    assert 面["租约号"] == 开["租约号"]
    assert 面["会话号"] == 开["会话号"]
    assert 客.get("/半截账").json(), "旧残局须落半截账"
    assert 客.get("/总线验").json()["核对位"] is True




def test_占用呼吸灯动画帧禁止入库(客):
    c = _库()
    try:
        for 帧 in ("占用·呼吸", "occupied-50%", "亮"):
            with pytest.raises(Exception):
                c.execute(
                    "UPDATE 总线台 SET 占用态=? WHERE 总线键='板甲:SPI0'", (帧,)
                )
        c.rollback()
        assert c.execute(
            "SELECT 占用态 FROM 总线台 WHERE 总线键='板甲:SPI0'"
        ).fetchone()[0] == "空闲"
    finally:
        c.close()




def test_夹具两匣分册断言(客):
    r = 客.post("/演示/夹具")
    assert r.status_code == 200, r.text
    结果 = r.json()["结果"]
    完整 = 结果["占线同票匣"]
    缺口 = 结果["半截缺口匣"]

    assert 完整 and all(x["通过"] for x in 完整)
    for x in 完整:
        assert x["再读"]["占用灯"] == "占用"
        assert x["再读"]["会话态"] == "开"
        assert x["再读"]["租约号"] == x["租约号"]
        assert x["再读"]["会话号"] == x["会话号"]

    assert 缺口 and all(x["通过"] for x in 缺口)
    for x in 缺口:
        assert x["再读"]["占用灯"] == "空闲"
        assert x["再读"]["会话态"] in ("无", "关", "无行")
        assert x["差异键"] == "半截占线"
        assert x["错码"] == "半截占线"
    assert r.json()["核对位"] is True
