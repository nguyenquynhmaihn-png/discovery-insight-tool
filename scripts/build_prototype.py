"""Fill the v0.2 prototype (mockups/mvp_prototype.html) with a real dataset.

The prototype ships with fictional ESG data written into the page. This script
replaces that block with the data in a data folder, so the review queue, the
transcript, the opportunity tree and the snapshot come from real interviews.

Only unapproved insights go into the review queue; approved ones go straight
into the tree, exactly like the pipeline. Tiers, objectives and other evidence
are left empty: they are human decisions, not something to generate.

Usage: python3 scripts/build_prototype.py [data_dir] [-o out.html]
  data_dir  default 'data'; try 'demo'
  -o        default <data_dir>/prototype.html
"""
import json, re, sys
from datetime import date
from pathlib import Path
from trust_checks import flag_questions, answered_question
from verify_quotes import speaker

ROOT = Path(__file__).resolve().parent.parent
TPL = next(p for p in (ROOT / "mockups" / "mvp_prototype.html", ROOT / "docs" / "index.html") if p.exists())
args = [a for a in sys.argv[1:] if not a.startswith("-")]
data_dir = ROOT / (args[0] if args else "data")
out = Path(sys.argv[sys.argv.index("-o") + 1]) if "-o" in sys.argv else data_dir / "prototype.html"

TYPE = {"behaviour": "Behaviour", "opinion": "Opinion", "feature_request": "Feature request"}
KIND = {"leading": "Leading question", "yes_no": "Yes/no question"}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
js = json.dumps
rd = lambda p: json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def obj(d):  # a JS object literal from a dict of already-encoded values
    return "{" + ",".join(f"{k}:{v}" for k, v in d.items()) + "}"


def main():
    tree = rd(data_dir / "opportunities" / "tree.json") or {"opportunities": []}
    opps = {o["id"]: o for o in tree["opportunities"]}
    people, dates, tx, rev, ins_done, nodes, node_of_title, snapshots = {}, {}, {}, [], [], [], {}, {}
    key_of, n_int, n_rev = {}, 0, 0

    for od in sorted(d for d in (data_dir / "organisations").glob("*") if d.is_dir()):
        org = rd(od / "organisation.json")
        profiles = {p["id"]: p for p in (rd(f) for f in sorted((od / "participants").glob("*.json")))}
        for idir in sorted(d for d in (od / "interviews").glob("*") if d.is_dir()):
            n_int += 1
            lines = (idir / "transcript.md").read_text(encoding="utf-8").splitlines()
            snap = rd(idir / "snapshot.json") or {}
            insights = rd(idir / "insights.json") or []
            pid = snap.get("participant_id") or (insights[0]["participant_id"] if insights else None)
            prof = profiles.get(pid, {})

            # person: the key 'P' is the participant whose interview is under review
            m = re.match(r"#\s*\S+\s*[—-]\s*([^(,]+)", lines[0]) if lines else None
            name = (m.group(1).strip() if m else pid) or "Participant"
            first = name.split()[0]
            key = "P" if pid not in key_of and not key_of else (first[0].upper() if first[0].upper() not in people else first[:2])
            key = "P" if not key_of else key
            key_of[pid] = key
            d = snap.get("date") or date.today().isoformat()
            y, mo, da = (int(x) for x in d.split("-"))
            shown = f"{da} {MONTHS[mo - 1]}"
            dates[key] = mo * 100 + da
            ptype = {"target_customer": "target", "adjacent_user": "adjacent", "expert": "expert"}[prof.get("participant_type", "expert")]
            people[key] = obj(dict(n=js(name), type=js(ptype), role=js(prof.get("role", "")),
                                   org=js(org.get("pseudonym", "")), why=js(prof.get("notes", "")),
                                   ints=js([[idir.name, shown]])))
            snapshots[key] = (idir.name, shown)

            # transcript: 'I' = interviewer, 'P' = participant, as labelled in the file
            for n, raw in enumerate(lines, 1):
                s, text = speaker(raw)
                if not s:
                    continue
                tx[n] = [("I" if s.lower().startswith("interviewer") else key), text]
            flagged = {f["line"]: f for f in flag_questions(lines)}

            for i in insights:
                mp = i.get("mapping") or {}
                if mp.get("rejected"):
                    continue
                title = (opps[mp["opportunity_id"]]["title"] if mp.get("approved") and mp.get("opportunity_id") in opps
                         else mp.get("proposed_title") or (opps.get(mp.get("opportunity_id")) or {}).get("title"))
                if title and title not in node_of_title:
                    node_of_title[title] = f"n{len(node_of_title) + 1}"
                    nodes.append([node_of_title[title], title])
                node = node_of_title.get(title)
                a, b = i["lines"]
                typ = TYPE.get(i["type"], "Opinion")
                sev = i.get("severity") if i.get("severity") != "unknown" else None
                asked = [n for n in answered_question(lines, a) if n in flagged]
                hit = flagged[asked[-1]] if asked else None  # the question nearest the quote
                weak = KIND.get(hit["kind"]) if hit else None
                note = i.get("interpretation_note") or ""
                if mp.get("approved"):
                    ins_done.append(obj(dict(id=js(i["id"]), node=js(node), p=js(key), type=js(typ), sev=js(sev),
                                             sm=js(i["statement"]), qs=js([[f"L{a}", i["quote"]]]), weak=js(weak))))
                    continue
                n_rev += 1
                flags, info = [], None
                if mp.get("action") == "parking_lot":
                    flags.append(["Out of scope", "Parked by the rule in outcome.md, not part of this outcome.",
                                  "Keep it in the parked group so it isn't lost, or drop it."])
                if mp.get("confidence") != "high":
                    flags.append([f"{mp.get('confidence', 'medium').capitalize()} confidence on the group",
                                  mp.get("reason", ""), "Pick the group that fits, or Unassigned to decide later."])
                if weak:
                    flags.append([weak, f'Answers "{hit["question"]}" (L{hit["line"]}): {hit["reason"]}.',
                                  "Keep as weak evidence or drop. A follow-up can get it in their own words."])
                if note.upper().startswith("TRANSCRIPT QUALITY"):
                    flags.append(["Transcript quality", note.split(":", 1)[-1].strip(),
                                  "Check the recording before relying on this one."])
                elif note:
                    info = note
                if i.get("needs_followup"):
                    flags.append(['No "why"', "The transcript does not show why they want it.",
                                  "Keep it, and add the follow-up so you ask next time."])
                rev.append(obj(dict(id=js(f"r{n_rev}"), q=js([[a, i["quote"]]]), type=js(typ), sev=js(sev),
                                    stmt=js(i["statement"]), node=js(node), weak=js(weak), flags=js(flags),
                                    info=js(info), fu=js(i.get("followup_question")))))

    if not people:
        sys.exit(f"No interviews found in {data_dir}")
    cur_key, (cur_int, cur_date) = list(snapshots.items())[-1][0], list(snapshots.values())[-1]
    proj = rd(data_dir / "project.json") or {}
    objectives = proj.get("objectives") or ["Objective 1 (not set)", "Objective 2 (not set)", "Objective 3 (not set)"]
    data = f"""/* ---------- DATA (generated by scripts/build_prototype.py from {data_dir.name}) ---------- */
const PEOPLE={{{",".join(f"{k}:{v}" for k, v in people.items())}}};
const DATE={js(dates)};
const DTS={js({v: f"{v % 100} {MONTHS[v // 100 - 1]}" for v in dates.values()})};
const pint=p=>PEOPLE[p].ints[PEOPLE[p].ints.length-1][0];
let NODES={js(nodes)}.map(([id,t,parent])=>({{id,t,parent:parent||null}}));
let INS=[{",".join(ins_done)}];
const TX={js(tx)};
const REV=[{",".join(rev)}];
let FU=[];
let LOG=[];
"""
    decisions = f"""const OBJ={js(list(objectives) + ["No clear fit"])};
const DEC={{}};
const OD=k=>DEC[k]||(DEC[k]={{tier:'Later',obj:3,why:''}});
let SUMMARY={js(proj.get("summary") or "Not written yet. After the review, write the one decision you want the reader to make.")},editSum=false;
const SRC=['Support tickets','Product analytics','Sales or CS notes','Stakeholder input','Desk research','My own observation'];
let OTHER=[];
"""
    html = TPL.read_text(encoding="utf-8")
    html = re.sub(r"/\* -+ DATA -+ \*/.*?(?=/\* -+ STATE)", lambda m: data, html, flags=re.S)
    html = re.sub(r"const OBJ=.*?(?=let otMode=)", lambda m: decisions, html, flags=re.S)
    html = html.replace("const dt=d=>d>=1000?d%100+' Oct':d%100+' Sep';", "const dt=d=>DTS[d]||d;")
    html = html.replace("'Priya'", "PEOPLE[CUR].n").replace("Priya's", "${PEOPLE[CUR].n}'s").replace("Priya", "${PEOPLE[CUR].n}")
    html = html.replace("'INT-005 L'+", "CUR_INT+' L'+").replace("new · INT-005", "new · '+CUR_INT+'")
    html = html.replace("INT-005", "${CUR_INT}").replace("'${CUR_INT}'", "CUR_INT")
    html = html.replace("7 Oct ·", "${CUR_DATE} ·").replace("(${PEOPLE[CUR].n}, 7 Oct)", "(${PEOPLE[CUR].n}, ${CUR_DATE})")
    html = html.replace("Fictional data. Objectives are examples, set once per product.",
                        f"Real interview data from {data_dir.name}. Objectives and tiers are not set yet.")
    html = html.replace("/* ---------- STATE ---------- */",
                        f"const CUR={js(cur_key)},CUR_INT={js(cur_int)},CUR_DATE={js(cur_date)};\n/* ---------- STATE ---------- */")
    out.write_text(html, encoding="utf-8")
    print(f"Built {out} from '{data_dir.name}': {n_int} interview(s), {n_rev} to review, "
          f"{len(ins_done)} already in the tree, {len(nodes)} problems")


if __name__ == "__main__":
    main()
