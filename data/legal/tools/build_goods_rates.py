"""Build api/app/rules/data/gst_goods_rates.json from the official notifications in data/legal/.

Sources (all eGazette copies, see data/legal/INDEX.md):
  9/2025-CT(Rate)  goods rate schedules I-VII, in force 22-09-2025 (rate = central tax; GST = 2 x CGST)
  14/2025-CT(Rate) bricks/tiles at 6% central tax, in force 22-09-2025
  10/2025-CT(Rate) nil-rated (exempt) goods, in force 22-09-2025
  amendments, transcribed below from their text with the gazette reference:
  19/2025-CT(Rate) (from 01-02-2026), 01/2026-CT(Rate) + corrigendum 06-05-2026 (from 01-05-2026),
  02/2026-CT(Rate) and 03/2026-CT(Rate) (from 01-11-2026).
Not loaded: rates before 22-09-2025 (1/2017 is not in data/legal), and special concessional notifications
(11/2025 petroleum operations, 12/2025 used vehicles, 13/2025 handicrafts).

Run from the repo root: python3 data/legal/tools/build_goods_rates.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEGAL = HERE.parent
sys.path.insert(0, str(HERE))
from parse_rate_schedules import parse  # noqa: E402

OUT = LEGAL.parent.parent / "api" / "app" / "rules" / "data" / "gst_goods_rates.json"
START = "2025-09-22"


def ref(n, sched, s_no):
    return f"{n} Sch {sched} S.No. {s_no}" if sched != "NIL" else f"{n} S.No. {s_no}"


def entries_from(path, notif, marker, nil=False):
    rows = parse((LEGAL / path).read_text(encoding="utf-8"), marker, nil=nil)
    return [{"ref": ref(notif, r["schedule"], r["s_no"]), "schedule": r["schedule"], "s_no": str(r["s_no"]),
             "codes": r["codes"], "except": r["except"], "description": r["description"],
             "rate": round(r["cgst_rate"] * 2, 3), "from": START, "to": None} for r in rows if r["codes"]]


def find(entries, notif, sched, s_no):
    return next(e for e in entries if e["ref"] == ref(notif, sched, s_no))


def end(e, last_day):
    e["to"] = last_day
    return e


def build():
    goods = entries_from("goods_rates_notification_9_2025_ctr_gazette.txt", "9/2025-CT(Rate)",
                         "NO. 9/2025-Central Tax (Rate)")
    nil = entries_from("goods_exemption_notification_10_2025_ctr_gazette.txt", "10/2025-CT(Rate)",
                       "No. 10/2025-Central Tax (Rate)", nil=True)
    # 14/2025-CT(Rate), G.S.R. 656(E): "rate of the central tax of 6 per cent" for its Schedule
    bricks = [{"ref": f"14/2025-CT(Rate) S.No. {n}", "schedule": "14/2025", "s_no": str(n), "codes": [c], "except": [],
               "description": d, "rate": 12.0, "from": START, "to": None}
              for n, c, d in [(1, "6815", "Fly ash bricks; Fly ash aggregates; Fly ash blocks"),
                              (2, "69010010", "Bricks of fossil meals or similar siliceous earths"),
                              (3, "69041000", "Building bricks"), (4, "69051000", "Earthen or roofing tiles")]]
    e = goods + bricks + nil
    new = lambda n, sched, s_no, codes, exc, desc, rate, start: {  # noqa: E731
        "ref": ref(n, sched, s_no), "schedule": sched, "s_no": s_no, "codes": codes, "except": exc,
        "description": desc, "rate": rate, "from": start, "to": None}

    # 19/2025-CT(Rate), G.S.R. 946(E), in force 01-02-2026
    a = "19/2025-CT(Rate)"
    e.append(new(a, "II", "4A", ["24031921", "24031929"], [], "Biris", 18.0, "2026-02-01"))
    for s_no, codes, exc, desc in [
            ("14", ["21069020"], [], "Pan masala"),
            ("15", ["2401"], [], "Unmanufactured tobacco; tobacco refuse [other than tobacco leaves]"),
            ("16", ["2402"], [], "Cigars, cheroots, cigarillos and cigarettes, of tobacco or of tobacco substitutes"),
            ("17", ["2403"], ["24031921", "24031929"], "Other manufactured tobacco and manufactured tobacco substitutes; "
             "homogenised or reconstituted tobacco; tobacco extracts and essences [other than biris]"),
            ("18", ["24041100"], [], "Products containing tobacco or reconstituted tobacco and intended for inhalation "
             "without combustion"),
            ("19", ["24041900"], [], "Products containing tobacco or nicotine substitutes and intended for inhalation "
             "without combustion")]:
        e.append(new(a, "III", s_no, codes, exc, desc, 40.0, "2026-02-01"))
    for x in e:  # "(c) the Schedule VII - 14%, and the entries relating thereto shall be omitted."
        if x["schedule"] == "VII":
            end(x, "2026-01-31")

    # 01/2026-CT(Rate), G.S.R. 328(E), in force 01-05-2026; corrigendum G.S.R. 339(E) of 06-05-2026:
    # 'for "2202 99 90" read "2202 91 00"' (Sch III S.No. 2)
    for sched, s_no, codes in [("I", 150, ["22029921", "22029929"]), ("I", 151, ["22029931", "22029939"]),
                               ("III", 2, ["22029100", "22029991", "22029999"]), ("III", 3, ["22029991", "22029999"])]:
        old = end(find(e, "9/2025-CT(Rate)", sched, s_no), "2026-04-30")
        e.append({**old, "ref": old["ref"] + " (as substituted by 01/2026-CT(Rate))", "codes": codes,
                  "from": "2026-05-01", "to": None})

    # 02/2026-CT(Rate), G.S.R. 921(E), in force 01-11-2026
    old = end(find(e, "9/2025-CT(Rate)", "I", 237), "2026-10-31")
    e.append({**old, "ref": old["ref"] + " (as substituted by 02/2026-CT(Rate))", "from": "2026-11-01", "to": None,
              "description": "All goods i.e. animal or vegetable fertilisers or organic fertilisers pre-packaged and "
                             "labelled. Explanation. - This entry includes, sea-weed extract based bio-stimulants, as "
                             "registered under Schedule VI to the Fertiliser (Inorganic, Organic or Mixed) (Control) "
                             "Order, 1985."})
    e.append(new("02/2026-CT(Rate)", "I", "272A", ["4012"], [], "Retreaded tractor tyres", 5.0, "2026-11-01"))
    old = end(find(e, "9/2025-CT(Rate)", "II", 138), "2026-10-31")
    e.append({**old, "ref": old["ref"] + " (as substituted by 02/2026-CT(Rate))", "from": "2026-11-01", "to": None,
              "description": "Retreaded or used pneumatic tyres of rubber (other than retreaded tractor tyres); solid "
                             "or cushion tyres, tyre treads and tyre flaps, of rubber"})

    # 03/2026-CT(Rate), G.S.R. 924(E), in force 01-11-2026: amends 10/2025 (nil-rated)
    e.append(new("03/2026-CT(Rate)", "NIL", "87A", ["12119013"], [], "Psyllium seeds (Isobgul/Isobgol)", 0.0,
                 "2026-11-01"))

    meta = {"generated_by": "data/legal/tools/build_goods_rates.py",
            "rate_meaning": "total GST % on intra-State supply (2 x central tax); IGST is the same total",
            "valid_from": START,
            "sources": ["9/2025-CT(Rate) G.S.R. 641(E)", "corrigendum G.S.R. 676(E)", "10/2025-CT(Rate) G.S.R. 660(E)",
                        "14/2025-CT(Rate) G.S.R. 656(E)", "19/2025-CT(Rate) G.S.R. 946(E)",
                        "01/2026-CT(Rate) G.S.R. 328(E) + corrigendum G.S.R. 339(E)", "02/2026-CT(Rate) G.S.R. 921(E)",
                        "03/2026-CT(Rate) G.S.R. 924(E)"],
            "not_loaded": ["rates before 22-09-2025", "11/2025 (petroleum operations)", "12/2025 (used vehicles)",
                           "13/2025 (handicrafts)", "services (11/2017 and amendments)"]}
    return {"meta": meta, "entries": e}


if __name__ == "__main__":
    data = build()
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"wrote {OUT} with {len(data['entries'])} entries")
