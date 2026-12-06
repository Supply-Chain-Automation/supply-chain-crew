"""E4: the deterministic exposure resolver. Pure logic runs on a snapshot that mirrors db/init.sql; the database test is skipped without Postgres."""
import pytest
from tools import exposure as ex

P = {"P-1001": ("32-bit Automotive MCU", "Semiconductor", True, 14400, 1200), "P-1002": ("Motor Controller Power MOSFET Module", "Semiconductor", True, 50400, 2400),
     "P-2001": ("BMS PCB Assembly (6-layer)", "PCB", True, 21600, 1200), "P-3001": ("Hall-Effect Throttle Sensor", "Sensor", False, 42000, 1200),
     "P-3002": ("6-axis IMU Sensor Module", "Sensor", True, 9600, 1200), "P-4001": ("IP67 Harness Connector", "Electrical", False, 240000, 6000),
     "P-5001": ("Li-ion 21700 Cell", "Battery", True, 2400000, 96000)}
S = {"S101": ("Formosa", "Taiwan", "Kaohsiung", "APPROVED"), "S102": ("Keelung PCB", "Taiwan", "Keelung", "APPROVED"),
     "S103": ("Hsinchu", "Taiwan", "Kaohsiung", "APPROVED"), "S201": ("Penang Semicon", "Malaysia", "Penang", "APPROVED"),
     "S202": ("Saigon Circuit", "Vietnam", "Cat Lai", "APPROVED"), "S301": ("Bengaluru Embedded", "India", None, "APPROVED"),
     "S302": ("Chennai Interconnect", "India", None, "APPROVED"), "S401": ("Shenzhen PowerCell", "China", "Yantian", "APPROVED"),
     "S402": ("Pune CellWorks", "India", None, "CONDITIONAL")}
LINKS = [("S101", "P-1001", "PRIMARY"), ("S201", "P-1001", "APPROVED_BACKUP"), ("S301", "P-1001", "APPROVED_BACKUP"),
         ("S101", "P-1002", "PRIMARY"), ("S201", "P-1002", "APPROVED_BACKUP"), ("S102", "P-2001", "PRIMARY"), ("S202", "P-2001", "APPROVED_BACKUP"),
         ("S103", "P-3001", "PRIMARY"), ("S301", "P-3001", "APPROVED_BACKUP"), ("S103", "P-3002", "PRIMARY"), ("S301", "P-3002", "APPROVED_BACKUP"),
         ("S302", "P-4001", "PRIMARY"), ("S401", "P-5001", "PRIMARY"), ("S402", "P-5001", "APPROVED_BACKUP")]
POS = [("PO-26-0412", "S101", "P-1001", "Kaohsiung", "IN_TRANSIT"), ("PO-26-0418", "S101", "P-1002", "Kaohsiung", "CONFIRMED"),
       ("PO-26-0421", "S102", "P-2001", "Keelung", "CONFIRMED"), ("PO-26-0425", "S103", "P-3002", "Kaohsiung", "IN_TRANSIT"),
       ("PO-26-0430", "S103", "P-3001", "Kaohsiung", "CONFIRMED"), ("PO-26-0433", "S401", "P-5001", "Yantian", "IN_TRANSIT"),
       ("PO-26-0437", "S302", "P-4001", "Chennai", "CONFIRMED"), ("PO-26-0001", "S401", "P-5001", "Yantian", "DELIVERED")]
SNAP = {"parts": {k: dict(part_name=v[0], category=v[1], is_critical=v[2], on_hand=v[3], daily=v[4]) for k, v in P.items()},
        "links": [dict(supplier_id=s, supplier_name=S[s][0], part_id=p, role=r, avl=S[s][3], country=S[s][1], port=S[s][2]) for s, p, r in LINKS],
        "pos": [dict(po_id=i, supplier_id=s, part_id=p, quantity=1, po_value_inr=1.0, expected_delivery="2026-12-20", status=st, origin_port=o) for i, s, p, o, st in POS]}


def resolve(scope, delay):
    out = ex.resolve_from_snapshot(SNAP, scope, delay)
    return out, {p["part_id"]: p for p in out["parts"]}


@pytest.mark.parametrize("lane,country,port,ok", [
    ("Taiwan ports", "Taiwan", "Kaohsiung", True), ("Yantian", "China", "Yantian", True), ("Shenzhen/Yantian port", "China", "Yantian", True),
    ("Kaohsiung", "Taiwan", "Kaohsiung", True), ("india", "India", None, True), ("Chennai", "India", None, False),
    ("Taiwan", "China", "Yantian", False), ("ab", "Taiwan", "Kaohsiung", False), ("Domestic", "India", "Domestic (road)", False)])
def test_lane_matching(lane, country, port, ok):
    assert ex.lane_matches(lane, country, port) is ok


def test_taiwan_lane_with_21_days_reproduces_the_demo_numbers():
    out, by = resolve({"lanes": ["Taiwan"]}, 21)
    assert set(by) == {"P-1001", "P-1002", "P-2001", "P-3001", "P-3002"}
    assert by["P-1001"]["gap_days"] == 14 and by["P-1001"]["shortfall_units"] == 16800 and by["P-1001"]["matched_by"] == "lane"
    assert by["P-3002"]["gap_days"] == 18 and by["P-3002"]["shortfall_units"] == 21600
    assert by["P-3001"]["gap_days"] < 0 and by["P-3001"]["shortfall_units"] == 0
    assert "P-5001" not in by and "P-4001" not in by


def test_labour_strike_at_yantian_keeps_p5001_on_watch():
    out, by = resolve({"lanes": ["Yantian"]}, 10)
    assert list(by) == ["P-5001"]
    p = by["P-5001"]
    assert p["days_of_cover"] == 25 and p["gap_days"] == -10 and p["shortfall_units"] == 0 and p["matched_by"] == "lane"
    assert p["eligible_backups"] == 0                    # S402 is CONDITIONAL, not APPROVED
    assert [x["po_id"] for x in out["open_pos"]] == ["PO-26-0433"]      # the DELIVERED PO is not open


def test_backup_hit_leaves_p1002_without_eligible_backups():
    out, by = resolve({"supplier_ids": ["S201"]}, None)
    assert set(by) == {"P-1001", "P-1002"}
    assert by["P-1002"]["eligible_backups"] == 0 and by["P-1001"]["eligible_backups"] == 1 and by["P-1001"]["eligible_backup_ids"] == ["S301"]
    assert all(not p["primary_hit"] and p["backup_hit"] and p["gap_days"] is None and p["shortfall_units"] is None and p["matched_by"] == "supplier"
               for p in by.values())
    assert out["open_pos"] == [] and {b["supplier_id"] for b in out["hit_backups"]} == {"S201"}


def test_category_scope_matches_parts_without_inventing_a_delay():
    out, by = resolve({"part_categories": ["Battery"]}, None)
    assert list(by) == ["P-5001"] and by["P-5001"]["matched_by"] == "category" and by["P-5001"]["primary_hit"]
    assert by["P-5001"]["gap_days"] is None and by["P-5001"]["delay_days"] is None and by["P-5001"]["eligible_backups"] == 0


def test_primary_supplier_id_hits_its_parts_and_open_pos():
    out, by = resolve({"supplier_ids": ["S103"]}, 12)
    assert set(by) == {"P-3001", "P-3002"} and by["P-3002"]["gap_days"] == 9 and by["P-3002"]["matched_by"] == "supplier"
    assert {p["po_id"] for p in out["open_pos"]} == {"PO-26-0430", "PO-26-0425"}


def test_lane_covering_a_backup_country_does_not_expose_the_primary():
    out, by = resolve({"lanes": ["Malaysia"]}, 7)
    assert by["P-1002"]["primary_hit"] is False and by["P-1002"]["delay_days"] is None and by["P-1002"]["matched_by"] == "lane"


def test_nothing_matches_means_empty_result():
    out, by = resolve({"lanes": ["Antarctica"], "supplier_ids": [], "part_categories": ["Glass"]}, 30)
    assert out["parts"] == [] and out["open_pos"] == [] and out["hit_backups"] == []


def test_count_eligible_backups_on_the_policy_snapshot():
    erp = {("S201", "P-1002"): {"role": "APPROVED_BACKUP", "avl": "APPROVED"}, ("S101", "P-1002"): {"role": "PRIMARY", "avl": "APPROVED"},
           ("S201", "P-1001"): {"role": "APPROVED_BACKUP", "avl": "APPROVED"}, ("S301", "P-1001"): {"role": "APPROVED_BACKUP", "avl": "APPROVED"},
           ("S402", "P-5001"): {"role": "APPROVED_BACKUP", "avl": "CONDITIONAL"}, "parts": {}}
    assert ex.count_eligible_backups(erp, "P-1002", {"S201"}) == 0
    assert ex.count_eligible_backups(erp, "P-1001", {"S201"}) == 1
    assert ex.count_eligible_backups(erp, "P-5001", set()) == 0


def test_resolve_exposure_uses_a_given_snapshot_and_parses_empty_delay():
    assert ex.resolve_exposure({"lanes": ["Yantian"]}, "", snapshot=SNAP)["worst_case_delay_days"] is None
    assert ex.resolve_exposure({"lanes": ["Yantian"]}, "10", snapshot=SNAP)["parts"][0]["gap_days"] == -10


def _db_up():
    try:
        from tools.db import get_engine
        with get_engine("ro").connect() as c:
            c.exec_driver_sql("SELECT 1")
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _db_up(), reason="ERP database not running")
def test_database_snapshot_gives_the_same_answers_as_the_fixture():
    out = ex.resolve_exposure({"lanes": ["Taiwan"]}, 21)
    by = {p["part_id"]: p for p in out["parts"]}
    assert by["P-1001"]["shortfall_units"] == 16800 and by["P-3002"]["shortfall_units"] == 21600 and "P-5001" not in by
    pen = {p["part_id"]: p for p in ex.resolve_exposure({"supplier_ids": ["S201"]}, None)["parts"]}
    assert pen["P-1002"]["eligible_backups"] == 0
