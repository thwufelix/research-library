#!/usr/bin/env python3
"""Research library + daily email builder for Felix's health econ research digest.

Runs in the cloud from the GitHub repo thwufelix/research-library.
data/library_master.json is the source of truth. Each save regenerates the Excel workbook
site/research_library.xlsx (downloadable from the website) and, via export-site, site/data/library.json.
This repo is public: never store private notes here.

Usage
  python3 digest_db.py add      <new_items.json> [--origin daily|backfill] [--date YYYY-MM-DD] [--out added.json]
  python3 digest_db.py email    <added.json> --date YYYY-MM-DD --html out.html [--checked "sources text"]
  python3 digest_db.py rebuild  (rebuild derived sheets only)
  python3 digest_db.py stats

new_items.json is a list of objects with keys:
  title, authors, journal, pub_date, link, doi (optional), topics (list from TOPICS),
  methods (optional str), summary (3-5 sentence English summary), relevance (one line)
"""
import argparse, datetime as dt, html, json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tagger
from collections import Counter, defaultdict

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # repo root
XLSX = os.path.join(ROOT, "site", "research_library.xlsx")       # generated, published with the site
JSON_MIRROR = os.path.join(ROOT, "data", "library_master.json")   # source of truth
BACKUP_DIR = None  # git history is the backup

TOPICS = [
    "Cancer Screening & Decision Modeling",
    "Health Econ & Cost-Effectiveness",
    "Health Inequality & Disparities",
    "Mental Health",
    "Causal Inference & Econometrics",
    "Behavioral & Experimental (Health)",
    "Telehealth & Digital Health",
    "WTP & Preference Elicitation",
]
SHEET_NAMES = {  # Excel sheet names max 31 chars, no special chars
    "Cancer Screening & Decision Modeling": "Cancer Screening",
    "Health Econ & Cost-Effectiveness": "Health Econ & CEA",
    "Health Inequality & Disparities": "Inequality & Disparities",
    "Mental Health": "Mental Health",
    "Causal Inference & Econometrics": "Causal Inference & Methods",
    "Behavioral & Experimental (Health)": "Behavioral & Experimental",
    "Telehealth & Digital Health": "Telehealth & Digital",
    "WTP & Preference Elicitation": "WTP & DCE",
}

LABEL_COLS = ["HSR Dimensions", "Methods", "Populations", "Countries", "Data Sources"]
LABEL_KEYS = {"HSR Dimensions": "hsr", "Methods": "methods", "Populations": "populations",
              "Countries": "countries", "Data Sources": "data_sources"}
COLUMNS = ["ID", "Date Added", "Title", "Authors", "Journal", "Journal Group", "Pub Date",
           "Topics"] + LABEL_COLS + ["Priority", "Design", "Summary", "Abstract", "License", "Why Relevant", "DOI", "Link",
           "Origin", "My Notes"]
CONFIG = os.path.join(HERE, "config.json")


def site_url():
    try:
        u = json.load(open(CONFIG)).get("site_url", "").strip()
        return u if not u or u.endswith("/") else u + "/"
    except Exception:
        return ""


def as_list(v):
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    return [x.strip() for x in str(v or "").split(";") if x.strip()]
WIDTHS = {"ID": 8, "Date Added": 11, "Title": 50, "Authors": 24, "Journal": 22, "Journal Group": 14,
          "Pub Date": 14, "Topics": 26, "Priority": 8, "Design": 28, "Methods": 22, "HSR Dimensions": 22,
          "Populations": 20, "Countries": 14, "Data Sources": 18, "Summary": 70, "Abstract": 90, "License": 12,
          "Why Relevant": 45, "DOI": 24, "Link": 30, "Origin": 9, "My Notes": 30}

JOURNAL_ALIASES = [
    (r"medrxiv|10\.1101/20\d\d\.", "medRxiv"),
    (r"\bssrn\b|papers\.ssrn\.com|10\.2139/ssrn", "SSRN"),
    (r"\barxiv\b|10\.48550/", "arXiv"),
    (r"american journal of health economics|\bajhe\b|/ajhe", "American Journal of Health Economics"),
    (r"european journal of health economics|\bejhe\b|s10198-", "European Journal of Health Economics"),
    (r"ssm\s*[-–:]?\s*population health|ssmph", "SSM - Population Health"),
    (r"american journal of public health|\bajph\b", "American Journal of Public Health"),
    (r"lancet public health|lanpub", "Lancet Public Health"),
    (r"journal of epidemiology (&|and) community health|\bjech\b|jech\.bmj", "Journal of Epidemiology & Community Health"),
    (r"social science (&|and) medicine|\bssm\b|socscimed", "Social Science & Medicine"),
    (r"journal of human resources|\bjhr\b|jhr\.uwpress", "Journal of Human Resources"),
    (r"journal of policy analysis (&|and) management|\bjpam\b|/pam\.", "Journal of Policy Analysis and Management"),
    (r"health services research|\b1475-6773\b|/hesr\.", "Health Services Research"),
    (r"value in health|jval\.", "Value in Health"),
    (r"medical decision making|/0272989x", "Medical Decision Making"),
    (r"new england journal of medicine|\bnejm\b", "New England Journal of Medicine"),
    (r"^journal of medical internet research", "Journal of Medical Internet Research"),
    (r"jama network open|jamanetworkopen", "JAMA Network Open"),
    (r"jama health forum|jama-health-forum", "JAMA Health Forum"),
    (r"jama internal medicine|jamainternalmedicine", "JAMA Internal Medicine"),
    (r"jama pediatrics", "JAMA Pediatrics"),
    (r"jama psychiatry", "JAMA Psychiatry"),
    (r"^jama\b|jamanetwork\.com/journals/jama/", "JAMA"),
    (r"health affairs scholar", "Health Affairs Scholar"),
    (r"health affairs|healthaffairs", "Health Affairs"),
    (r"journal of health economics|jhealeco", "Journal of Health Economics"),
    (r"^health economics|\bhec\.", "Health Economics"),
    (r"health policy|healthpol", "Health Policy"),
    (r"labou?r economics|labeco", "Labour Economics"),
    (r"econometrica|ecta", "Econometrica"),
    (r"aer:? insights|aeri\.", "AER: Insights"),
    (r"aej:? ?applied|applied economics|/app\.|\bapp\.", "AEJ: Applied Economics"),
    (r"aej:? ?(economic )?policy|economic policy|\bpol\.", "AEJ: Economic Policy"),
    (r"aej:? ?macro|\bmac\.", "AEJ: Macroeconomics"),
    (r"aej:? ?micro|\bmic\.", "AEJ: Microeconomics"),
    (r"american economic review|^aer\b|\baer\.", "American Economic Review"),
    (r"bmj global health|bmjgh", "BMJ Global Health"),
    (r"bmj open|bmjopen", "BMJ Open"),
    (r"^bmj\b|\bbmj-", "BMJ"),
    (r"nber", "NBER Working Paper"),
]
GROUPS = [
    ("medRxiv", "Preprints"), ("SSRN", "Preprints"), ("arXiv", "Preprints"),
    ("American Journal of Public Health", "Public health"), ("Lancet Public Health", "Public health"),
    ("Journal of Epidemiology & Community Health", "Public health"), ("SSM - Population Health", "Public health"),
    ("American Journal of Health Economics", "Econ field journals"), ("European Journal of Health Economics", "Econ field journals"),
    ("Journal of Human Resources", "Econ field journals"), ("Journal of Policy Analysis", "Econ field journals"),
    ("Social Science & Medicine", "HSR & medicine"), ("Health Services Research", "HSR & medicine"),
    ("Value in Health", "HSR & medicine"), ("Medical Decision Making", "HSR & medicine"),
    ("New England Journal of Medicine", "HSR & medicine"), ("JMIR", "JMIR"), ("Journal of Medical Internet Research", "JMIR"),
    ("JAMA", "JAMA Network"), ("BMJ", "BMJ Group"), ("AER", "AEA"), ("AEJ", "AEA"),
    ("American Economic", "AEA"), ("NBER", "NBER"), ("Health Affairs", "Health Affairs"),
    ("Journal of Health Economics", "Elsevier"), ("Health Policy", "Elsevier"),
    ("Labour Economics", "Elsevier"), ("Health Economics", "Wiley"), ("Econometrica", "Econometric Society"),
]

# ---------- helpers ----------

def norm_title(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def norm_link(u):
    """Article-specific link key; listing pages (newonline etc.) return ''."""
    u = str(u or "").strip().lower()
    if not u.startswith("http") or re.search(r"newonline|/journals/[^/]+/?$|forthcoming$", u):
        return ""
    u = re.sub(r"^https?://(www\.)?", "", u).split("#")[0].rstrip("/")
    u = re.sub(r"[?&]+from=f$", "", u).rstrip("&")
    return u


def extract_doi(*texts):
    for t in texts:
        if not t:
            continue
        m = re.search(r"(10\.\d{4,9}/[^\s\"<>]+)", t)
        if m:
            return m.group(1).rstrip(".,;)").lower()
    return ""


def normalize_journal(j, link=""):
    s = (j or "").strip()
    probe = (s + " " + (link or "")).lower()
    for pat, name in JOURNAL_ALIASES:
        if re.search(pat, s.lower()):
            return name
    for pat, name in JOURNAL_ALIASES:
        if re.search(pat, probe):
            return name
    return s or "Unknown"


def journal_group(j):
    for key, g in GROUPS:
        if j.startswith(key) or key in j:
            return g
    return "Other"


def clean_topics(topics):
    out = []
    for t in topics or []:
        t = t.strip()
        match = next((T for T in TOPICS if T.lower() == t.lower()), None)
        if match is None:  # loose match on first word(s)
            match = next((T for T in TOPICS if t.lower()[:8] in T.lower()), None)
        if match and match not in out:
            out.append(match)
    return out


def key_of(rec):
    return ("doi:" + rec["DOI"]) if rec.get("DOI") else ("t:" + norm_title(rec.get("Title")))

# ---------- load / save ----------

def load_records():
    if not os.path.exists(JSON_MIRROR):
        return []
    recs = json.load(open(JSON_MIRROR, encoding="utf-8"))
    for rec in recs:
        for c in COLUMNS:
            rec.setdefault(c, "")
            if rec[c] is None:
                rec[c] = ""
    return recs


def backup():
    """No-op: every change is committed to git."""
    return


HEAD_FILL = PatternFill("solid", fgColor="1F3A5F")
HEAD_FONT = Font(bold=True, color="FFFFFF")
PRIO_FILL = PatternFill("solid", fgColor="FFF4CE")
THIN = Border(bottom=Side(style="thin", color="DDDDDD"))


def write_table(ws, recs, cols):
    ws.append(cols)
    for c in range(1, len(cols) + 1):
        cell = ws.cell(row=1, column=c)
        cell.fill, cell.font = HEAD_FILL, HEAD_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for rec in recs:
        ws.append([rec.get(c, "") for c in cols])
        r = ws.max_row
        for ci, c in enumerate(cols, 1):
            cell = ws.cell(row=r, column=ci)
            cell.alignment = Alignment(vertical="top", wrap_text=c in ("Title", "Summary", "Abstract", "Why Relevant", "Authors", "Topics", "My Notes", "Design") or c in LABEL_COLS)
            cell.border = THIN
            if c == "Link" and rec.get("Link"):
                cell.hyperlink = rec["Link"]
                cell.font = Font(color="1155CC", underline="single")
            if c == "Title" and rec.get("Link"):
                cell.hyperlink = rec["Link"]
                cell.font = Font(bold=True, color="1F3A5F")
            if rec.get("Priority") and c in ("ID", "Title", "Priority"):
                cell.fill = PRIO_FILL
    for ci, c in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(ci)].width = WIDTHS.get(c, 15)
    ws.freeze_panes = "D2" if "Title" in cols[:3] else "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{max(ws.max_row, 1)}"


def sort_recs(recs):
    return sorted(recs, key=lambda r: (str(r.get("Date Added", "")), str(r.get("ID", ""))), reverse=True)


def save_records(recs):
    recs = sort_recs(recs)
    wb = Workbook()
    ov = wb.active
    ov.title = "Overview"

    ws = wb.create_sheet("All Articles")
    write_table(ws, recs, COLUMNS)

    sub_cols = ["ID", "Date Added", "Title", "Authors", "Journal", "Pub Date", "Topics", "HSR Dimensions",
                "Methods", "Populations", "Countries", "Priority", "Summary", "Why Relevant", "Link"]
    for t in TOPICS:
        ws_t = wb.create_sheet(SHEET_NAMES[t])
        write_table(ws_t, [r for r in recs if t in str(r.get("Topics", "")).split("; ")], sub_cols)

    ws_j = wb.create_sheet("By Journal")
    by_j = sorted(recs, key=lambda r: (str(r.get("Journal Group")), str(r.get("Journal")), str(r.get("Date Added"))), reverse=False)
    by_j = sorted(by_j, key=lambda r: (str(r.get("Journal Group")), str(r.get("Journal"))))
    write_table(ws_j, by_j, ["Journal Group", "Journal", "Date Added", "Pub Date", "Title", "Authors",
                             "Topics", "Summary", "Link", "ID"])
    ws_j.freeze_panes = "C2"

    # ---- Overview ----
    title_font = Font(bold=True, size=14, color="1F3A5F")
    ov["A1"] = "Health Econ Research Library"
    ov["A1"].font = title_font
    ov["A2"] = f"Total articles: {len(recs)}    Last updated: {dt.datetime.now():%Y-%m-%d %H:%M}"
    ov["A3"] = "Generated automatically each day from the online library. Download a fresh copy from the website; the 'My Notes' column is for your own copy."
    ov["A3"].font = Font(italic=True, color="777777")

    groups = sorted({r.get("Journal Group", "Other") for r in recs})
    row = 5
    ov.cell(row=row, column=1, value="Topic \\ Journal group").font = HEAD_FONT
    ov.cell(row=row, column=1).fill = HEAD_FILL
    for gi, g in enumerate(groups, 2):
        c = ov.cell(row=row, column=gi, value=g)
        c.font, c.fill = HEAD_FONT, HEAD_FILL
    c = ov.cell(row=row, column=len(groups) + 2, value="Total")
    c.font, c.fill = HEAD_FONT, HEAD_FILL
    for t in TOPICS:
        row += 1
        ov.cell(row=row, column=1, value=t)
        tot = 0
        for gi, g in enumerate(groups, 2):
            n = sum(1 for r in recs if r.get("Journal Group") == g and t in str(r.get("Topics", "")).split("; "))
            ov.cell(row=row, column=gi, value=n or None)
            tot += n
        ov.cell(row=row, column=len(groups) + 2, value=tot).font = Font(bold=True)

    row += 2
    ov.cell(row=row, column=1, value="Journal").font = HEAD_FONT
    ov.cell(row=row, column=1).fill = HEAD_FILL
    ov.cell(row=row, column=2, value="Articles").font = HEAD_FONT
    ov.cell(row=row, column=2).fill = HEAD_FILL
    ov.cell(row=row, column=3, value="Most recent").font = HEAD_FONT
    ov.cell(row=row, column=3).fill = HEAD_FILL
    jc = Counter(r.get("Journal") for r in recs)
    latest = defaultdict(str)
    for r in recs:
        latest[r.get("Journal")] = max(latest[r.get("Journal")], str(r.get("Date Added")))
    for j, n in jc.most_common():
        row += 1
        ov.cell(row=row, column=1, value=j)
        ov.cell(row=row, column=2, value=n)
        ov.cell(row=row, column=3, value=latest[j])

    ov.column_dimensions["A"].width = 38
    for ci in range(2, len(groups) + 3):
        ov.column_dimensions[get_column_letter(ci)].width = 16

    tmp = XLSX + ".tmp.xlsx"
    wb.save(tmp)
    os.replace(tmp, XLSX)
    with open(JSON_MIRROR, "w", encoding="utf-8") as f:
        json.dump(recs, f, ensure_ascii=False, indent=1, default=str)

# ---------- commands ----------

def cmd_add(path, origin, date, out):
    items = json.load(open(path, encoding="utf-8"))
    recs = load_records()
    index = {key_of(r): r for r in recs}
    tindex = {norm_title(r.get("Title")): r for r in recs}
    lindex = {norm_link(r.get("Link")): r for r in recs if norm_link(r.get("Link"))}
    next_id = 1 + max([int(str(r["ID"]).lstrip("R") or 0) for r in recs if str(r.get("ID", "")).startswith("R")] or [0])
    added, dupes = [], []
    for it in items:
        title = (it.get("title") or "").strip()
        if not title:
            continue
        link = (it.get("link") or "").strip()
        doi = (it.get("doi") or "").strip().lower() or extract_doi(link)
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
        journal = normalize_journal(it.get("journal", ""), link)
        topics = clean_topics(it.get("topics"))
        design = it.get("design", "")
        if isinstance(it.get("methods"), str) and not design:  # v1 input: "methods" was the design line
            design, it["methods"] = it["methods"], []
        rec = {
            "ID": f"R{next_id:04d}", "Date Added": it.get("date_added") or date, "Title": title,
            "Authors": it.get("authors", ""), "Journal": journal, "Journal Group": journal_group(journal),
            "Pub Date": it.get("pub_date", ""), "Topics": "; ".join(topics),
            "Priority": "★" if (it.get("priority") or "Cancer Screening & Decision Modeling" in topics) else "",
            "Design": design, "Summary": it.get("summary", ""),
            "Abstract": clean_abstract(it.get("abstract", "")) if it.get("license") else "",
            "License": (it.get("license") or "").strip() if it.get("abstract") else "",
            "Why Relevant": it.get("relevance", ""), "DOI": doi, "Link": link or (f"https://doi.org/{doi}" if doi else ""),
            "Origin": origin, "My Notes": "",
        }
        # multi-labels: given labels first, then rule-based labels to fill gaps
        auto = tagger.rule_tags(" ".join([title, design, rec["Summary"], rec["Why Relevant"]]))
        for col in LABEL_COLS:
            key = LABEL_KEYS[col]
            given = [tagger.canonical(key, v) for v in as_list(it.get(key))]
            vals = []
            for v in given + (auto[key] if not given or it.get("augment_labels", False) else []):
                if v and v not in vals:
                    vals.append(v)
            rec[col] = "; ".join(vals)
        k = key_of(rec)
        existing = index.get(k) or tindex.get(norm_title(title)) or lindex.get(norm_link(rec["Link"]))
        if existing:
            # fill blanks in the existing record, never overwrite notes
            for c in ("Summary", "Abstract", "License", "Authors", "Pub Date", "Design", "DOI", "Link", "Why Relevant") + tuple(LABEL_COLS):
                if not existing.get(c) and rec.get(c):
                    existing[c] = rec[c]
            if rec["Topics"]:
                merged = clean_topics(str(existing.get("Topics", "")).split("; ") + topics)
                existing["Topics"] = "; ".join(merged)
            dupes.append(existing["ID"])
            continue
        recs.append(rec)
        index[k] = rec
        tindex[norm_title(title)] = rec
        if norm_link(rec["Link"]):
            lindex[norm_link(rec["Link"])] = rec
        added.append(rec)
        next_id += 1
    backup()
    save_records(recs)
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(added, f, ensure_ascii=False, indent=1, default=str)
    print(json.dumps({"added": len(added), "duplicates_skipped": len(dupes), "total": len(recs)}))


def cmd_retag(force=False):
    """Fill empty label columns with rule-based labels (used for backfilled records)."""
    recs = load_records()
    n = 0
    for r in recs:
        auto = tagger.rule_tags(" ".join(str(r.get(c, "")) for c in ("Title", "Design", "Summary", "Why Relevant")))
        for col in LABEL_COLS:
            if force or not r.get(col):
                r[col] = "; ".join(auto[LABEL_KEYS[col]])
                n += 1
    backup()
    save_records(recs)
    print(json.dumps({"records": len(recs), "fields_filled": n}))


def cmd_enrich(path):
    """Overwrite summary/design/labels of existing records by ID (used to upgrade backfilled records)."""
    items = json.load(open(path, encoding="utf-8"))
    recs = load_records()
    byid = {r["ID"]: r for r in recs}
    done, missing, deleted = 0, [], []
    for it in items:
        r = byid.get(it.get("id"))
        if not r:
            missing.append(it.get("id")); continue
        if it.get("delete_duplicate_of"):
            keep = byid.get(it["delete_duplicate_of"])
            if keep and not r.get("My Notes"):
                recs.remove(r); deleted.append(r["ID"])
            continue
        if it.get("link"):
            r["Link"] = it["link"]
        if it.get("doi"):
            r["DOI"] = re.sub(r"^https?://(dx\.)?doi\.org/", "", it["doi"].strip().lower())
            if not str(r.get("Link", "")).startswith("http") or "newonline" in str(r.get("Link")) or "(" in str(r.get("Link")):
                r["Link"] = "https://doi.org/" + r["DOI"]
        if it.get("summary"): r["Summary"] = it["summary"]
        if it.get("abstract") and it.get("license"):
            r["Abstract"], r["License"] = clean_abstract(it["abstract"]), it["license"].strip()
        if it.get("design"): r["Design"] = it["design"]
        if it.get("authors") and len(str(it["authors"])) > len(str(r.get("Authors", ""))): r["Authors"] = it["authors"]
        if it.get("topics"):
            t = clean_topics(it["topics"])
            if t: r["Topics"] = "; ".join(t)
        for col in LABEL_COLS:
            key = LABEL_KEYS[col]
            if key in it:
                vals = []
                for v in as_list(it[key]):
                    v = tagger.canonical(key, v)
                    if v and v not in vals: vals.append(v)
                r[col] = "; ".join(vals)
        r["Priority"] = "★" if "Cancer Screening & Decision Modeling" in str(r.get("Topics")) else ""
        done += 1
    backup()
    save_records(recs)
    print(json.dumps({"enriched": done, "deleted": deleted, "missing": missing}))


def cmd_export_site(out):
    """Write the public site data file (no personal notes)."""
    recs = sort_recs(load_records())
    papers = []
    for r in recs:
        papers.append({
            "id": r["ID"], "added": str(r.get("Date Added", "")), "title": r.get("Title", ""),
            "authors": r.get("Authors", ""), "journal": r.get("Journal", ""), "group": r.get("Journal Group", ""),
            "pub_date": str(r.get("Pub Date", "")), "topics": as_list(r.get("Topics")),
            "hsr": as_list(r.get("HSR Dimensions")), "methods": as_list(r.get("Methods")),
            "populations": as_list(r.get("Populations")), "countries": as_list(r.get("Countries")),
            "data_sources": as_list(r.get("Data Sources")), "priority": bool(r.get("Priority")),
            "design": r.get("Design", ""), "summary": r.get("Summary", ""), "abstract": r.get("Abstract", ""), "license": r.get("License", ""),
            "relevance": r.get("Why Relevant", ""),
            "doi": r.get("DOI", ""), "link": r.get("Link", ""),
        })
    meta = {
        "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "count": len(papers), "topics": TOPICS,
        "vocab": {k: [n for n, _ in v] for k, v in tagger.VOCAB.items()},
    }
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "papers": papers}, f, ensure_ascii=False, indent=1)
    print(json.dumps({"exported": len(papers), "file": out}))


def esc(s):
    return html.escape(str(s or ""))


def clean_abstract(a):
    """Plain-text abstract from JATS/HTML: inline tags (italic, sup, sub) are dropped in place,
    section titles become "Heading: ", block tags become paragraph breaks, and entities that
    publishers escaped twice (&amp;lt;) are decoded fully. Whitespace inside the markup never
    creates a paragraph."""
    BR = "\x00"
    a = re.sub(r"\s+", " ", str(a or ""))
    # pretty-printed XML puts spaces around inline elements: glue super/subscripts and
    # drop the space between a closing inline tag and following punctuation
    a = re.sub(r"(?i)\s*(<(?:jats:)?(?:sup|sub)\b[^>]*>)\s*", r"\1", a)
    a = re.sub(r"(?i)\s*(</(?:jats:)?(?:sup|sub)>)", r"\1", a)
    a = re.sub(r"(?i)(</(?:jats:)?(?:sup|sub|italic|bold|i|b|em|strong)>)\s+(?=[-,.;:)\]])", r"\1", a)
    a = re.sub(r"(?i)\s+(</(?:jats:)?(?:italic|bold|i|b|em|strong)>)", r"\1", a)
    a = re.sub(r"(?i)(<(?:jats:)?(?:italic|bold|i|b|em|strong)\b[^>]*>)\s+", r"\1", a)
    a = re.sub(r"(?i)<\s*(h\d|jats:title|title)\b[^>]*>(.*?)<\s*/\s*\1\s*>",
               lambda m: BR + re.sub(r"<[^>]+>", "", m.group(2)).strip().rstrip(":") + ": ", a)
    a = re.sub(r"(?i)<\s*/?\s*(p|jats:p|br|sec|jats:sec|div|abstract|jats:abstract)\b[^>]*>", BR, a)
    a = re.sub(r"<[^>]+>", "", a)          # inline markup: italic, bold, sup, sub, ...
    for _ in range(3):                     # decode after tags are gone, so "&lt;" never looks like a tag
        b = html.unescape(a)
        if b == a:
            break
        a = b
    paras = []
    for chunk in a.split(BR):
        chunk = re.sub(r"\s+", " ", chunk).strip()
        if not chunk:
            continue
        if paras and re.fullmatch(r"[A-Z][\w ,&/()-]{1,50}:", paras[-1]):
            paras[-1] = paras[-1] + " " + chunk
        else:
            paras.append(chunk)
    out = "\n\n".join(paras)
    return re.sub(r"^Abstract\s*:?\s*", "", out, flags=re.I).strip()


def abstract_html(a, size=14):
    out = []
    for para in str(a).split("\n\n"):
        m = re.match(r"^([A-Z][A-Za-z ,&/-]{2,40}):\s+(.*)$", para, re.S)
        if m:
            out.append(f'<p style="margin:0 0 6px;font-size:{size}px;"><b>{esc(m.group(1))}:</b> {esc(m.group(2))}</p>')
        else:
            out.append(f'<p style="margin:0 0 6px;font-size:{size}px;">{esc(para)}</p>')
    return "".join(out)


def is_preprint(r):
    return journal_group(str(r.get("Journal", ""))) == "Preprints"


def load_methods_note(path):
    """Methods note JSON: {"method", "title", "body" (paragraphs separated by blank lines),
    "references": [{"citation", "url"}]}. Returns None when absent or incomplete."""
    if not path or not os.path.exists(path):
        return None
    n = json.load(open(path, encoding="utf-8"))
    if not (n.get("title") and n.get("body") and n.get("references")):
        return None
    return n


def cmd_email(path, date, out_html, checked, methods_path=None):
    added = json.load(open(path, encoding="utf-8"))
    note = load_methods_note(methods_path)
    recs = load_records()
    total = len(recs)
    journal_items = [r for r in added if not is_preprint(r)]
    preprints = [r for r in added if is_preprint(r)]
    groups = defaultdict(list)
    for r in journal_items:
        ts = [t for t in str(r.get("Topics", "")).split("; ") if t]
        groups[ts[0] if ts else "Other"].append(r)
    order = [t for t in TOPICS if t in groups] + [t for t in groups if t not in TOPICS]

    NAVY, MUTED, LINE, AMBER = "#1F3A5F", "#6B7280", "#E5E7EB", "#B45309"
    SITE = site_url()
    COLORS = {
        "Cancer Screening & Decision Modeling": "#B45309", "Health Econ & Cost-Effectiveness": "#1D4ED8",
        "Health Inequality & Disparities": "#7C3AED", "Mental Health": "#0F766E",
        "Causal Inference & Econometrics": "#374151", "Behavioral & Experimental (Health)": "#BE185D",
        "Telehealth & Digital Health": "#0369A1", "WTP & Preference Elicitation": "#15803D",
    }

    def chip(t, label=None):
        c = COLORS.get(t, "#4B5563")
        return (f'<span style="display:inline-block;margin:0 4px 4px 0;padding:2px 8px;border-radius:10px;'
                f'font-size:11px;color:{c};border:1px solid {c};">{esc(label or t)}</span>')

    def tag(text, color):
        return (f'<span style="display:inline-block;font-size:10.5px;letter-spacing:.5px;padding:1px 6px;'
                f'border:1px solid {color};color:{color};border-radius:3px;margin-right:6px;">{esc(text)}</span>')

    def card(r, c):
        out = []
        star = f'<span style="color:{AMBER};">★ </span>' if r.get("Priority") else ""
        title = esc(r.get("Title"))
        link = r.get("Link")
        ttl = (f'<a href="{esc(link)}" style="color:{NAVY};text-decoration:none;">{title}</a>' if link else title)
        out.append(f'<div style="margin:0 0 18px;padding:12px 14px;border-left:4px solid {c};background:#F9FAFB;border-radius:4px;">')
        if is_preprint(r):
            out.append(f'<div style="margin-bottom:4px;">{tag("PREPRINT · NOT PEER REVIEWED", AMBER)}</div>')
        out.append(f'<div style="font-size:15px;font-weight:bold;">{star}{ttl}</div>')
        meta = " · ".join(x for x in [esc(r.get("Journal")), esc(r.get("Pub Date"))] if x)
        out.append(f'<div style="font-size:12px;color:{MUTED};margin:2px 0 8px;">{meta}'
                   + (f'<br>{esc(r.get("Authors"))}' if r.get("Authors") else "") + "</div>")
        if r.get("Abstract"):
            out.append(f'<div style="font-size:11px;letter-spacing:.5px;color:{MUTED};margin-bottom:4px;">'
                       f'ORIGINAL ABSTRACT · {esc(r.get("License") or "open access")}</div>')
            out.append(f'<div style="margin:0 0 8px;">{abstract_html(r.get("Abstract"))}</div>')
        if r.get("Summary") and (not r.get("Abstract") or len(str(r.get("Abstract"))) < 400):
            out.append(f'<div style="font-size:11px;letter-spacing:.5px;color:{MUTED};margin-bottom:4px;">SUMMARY BY CLAUDE</div>')
            out.append(f'<p style="margin:0 0 6px;font-size:14px;">{esc(r.get("Summary"))}</p>')
            if link and not r.get("Abstract"):
                out.append(f'<div style="font-size:12px;margin-bottom:8px;"><a href="{esc(link)}" style="color:{NAVY};">Original abstract →</a></div>')
        if r.get("Design"):
            out.append(f'<div style="font-size:13px;margin-bottom:4px;"><b>Design:</b> {esc(r.get("Design"))}</div>')
        if r.get("Why Relevant"):
            out.append(f'<div style="font-size:13px;margin-bottom:6px;"><b>Relevance:</b> {esc(r.get("Why Relevant"))}</div>')
        labels = []
        for col in ("Methods", "Populations", "Countries", "Data Sources", "HSR Dimensions"):
            labels += as_list(r.get(col))
        if labels:
            out.append(f'<div style="font-size:12px;color:{MUTED};margin-bottom:6px;"><b>Labels:</b> {esc(" · ".join(labels))}</div>')
        others = [x for x in str(r.get("Topics", "")).split("; ") if x]
        lib = (f' &nbsp;<a href="{esc(SITE)}#/p/{esc(r.get("ID"))}" style="font-size:12px;color:{NAVY};">Open in library →</a>'
               if SITE else "")
        out.append('<div>' + "".join(chip(x) for x in others)
                   + f'<span style="font-size:11px;color:{MUTED};"> &nbsp;ID {esc(r.get("ID"))}</span>{lib}</div>')
        out.append("</div>")
        return out

    p = []
    p.append('<div style="font-family:Helvetica,Arial,sans-serif;max-width:680px;margin:0 auto;color:#111827;line-height:1.5;">')
    p.append(f'<div style="border-top:6px solid {NAVY};border-left:1px solid {LINE};border-right:1px solid {LINE};padding:16px 22px 8px;border-radius:8px 8px 0 0;">'
             f'<div style="font-size:12px;letter-spacing:1px;color:{MUTED};">DAILY HEALTH ECON RESEARCH DIGEST</div>'
             f'<div style="font-size:22px;font-weight:bold;margin-top:4px;color:{NAVY};">{esc(date)}</div>'
             + (f'<div style="margin-top:8px;font-size:13px;"><a href="{esc(SITE)}#/d/{esc(date)}" style="color:{NAVY};">'
                f'Open today\'s list in the library →</a> &nbsp;·&nbsp; <a href="{esc(SITE)}" style="color:{NAVY};">Browse all papers →</a></div>'
                if SITE else "")
             + '</div>')
    p.append(f'<div style="border:1px solid {LINE};border-top:none;padding:16px 22px;border-radius:0 0 8px 8px;">')

    if journal_items:
        jcount = Counter(r.get("Journal") for r in journal_items)
        p.append(f'<p style="margin:0 0 8px;font-size:15px;"><b>{len(journal_items)} new relevant '
                 f'{"paper" if len(journal_items)==1 else "papers"} today</b> '
                 f'<span style="color:{MUTED};">({esc(", ".join(f"{j} {n}" for j, n in jcount.most_common()))})</span></p>')
        p.append('<p style="margin:0 0 4px;">' + "".join(chip(t, f"{t} · {len(groups[t])}") for t in order) + "</p>")
        for t in order:
            c = COLORS.get(t, "#4B5563")
            p.append(f'<h3 style="margin:22px 0 10px;padding-bottom:4px;font-size:16px;color:{c};'
                     f'border-bottom:2px solid {c};">{esc(t)}</h3>')
            for r in groups[t]:
                p += card(r, c)
    else:
        p.append('<p style="font-size:15px;margin:0 0 6px;"><b>No new journal articles today.</b></p>'
                 + (f'<p style="font-size:13px;color:{MUTED};margin:0;">Below: new working papers and preprints, '
                    f'and a short methods note.</p>' if (preprints or note) else ""))

    if preprints:
        p.append(f'<h3 style="margin:24px 0 6px;padding-bottom:4px;font-size:16px;color:{AMBER};'
                 f'border-bottom:2px solid {AMBER};">Working papers &amp; preprints</h3>')
        p.append(f'<p style="font-size:12px;color:{MUTED};margin:0 0 12px;">Not yet peer reviewed. '
                 f'Findings may change before journal publication.</p>')
        for r in preprints:
            p += card(r, AMBER)

    if note:
        p.append(f'<div style="margin:24px 0 8px;padding:14px 16px;border:1px solid {LINE};border-top:4px solid #374151;border-radius:6px;">')
        p.append(f'<div style="font-size:11px;letter-spacing:1px;color:{MUTED};">METHODS NOTE'
                 + (f' · {esc(note.get("method"))}' if note.get("method") else "") + '</div>')
        p.append(f'<div style="font-size:16px;font-weight:bold;margin:4px 0 8px;color:#111827;">{esc(note["title"])}</div>')
        for para in str(note["body"]).split("\n\n"):
            if para.strip():
                p.append(f'<p style="margin:0 0 8px;font-size:14px;">{esc(para.strip())}</p>')
        p.append(f'<div style="font-size:12px;font-weight:bold;margin:10px 0 4px;">References</div><ol style="margin:0;padding-left:18px;font-size:12px;color:#374151;">')
        for ref in note["references"]:
            cit = esc(ref.get("citation"))
            url = ref.get("url")
            p.append(f'<li style="margin-bottom:3px;">{cit}' + (f' <a href="{esc(url)}" style="color:{NAVY};">{esc(url)}</a>' if url else "") + '</li>')
        p.append('</ol>')
        p.append(f'<div style="font-size:11px;color:{MUTED};margin-top:8px;">Written by Claude from the references above. '
                 f'Check the original sources before citing.</div></div>')

    if checked:
        p.append(f'<p style="font-size:12px;color:{MUTED};margin-top:18px;">Sources checked: {esc(checked)}</p>')
    tc = Counter()
    for r in recs:
        for t in str(r.get("Topics", "")).split("; "):
            if t:
                tc[t] += 1
    p.append(f'<div style="margin-top:18px;padding:10px 12px;background:#EEF2F7;border-radius:6px;font-size:12px;color:#374151;">'
             f'<b>Research library:</b> {total} papers. '
             + esc(" · ".join(f"{SHEET_NAMES.get(t, t)} {tc[t]}" for t in TOPICS if tc[t]))
             + (f'<br><a href="{esc(SITE)}" style="color:{NAVY};">{esc(SITE)}</a>'
                f' &nbsp;·&nbsp; <a href="{esc(SITE)}research_library.xlsx" style="color:{NAVY};">Download Excel</a>' if SITE else "")
             + '</div>')
    p.append("</div></div>")
    body = "\n".join(p)
    with open(out_html, "w", encoding="utf-8") as f:
        f.write(body)
    nj, npp = len(journal_items), len(preprints)
    if nj:
        subject = f"Research Digest {date} — {nj} new paper{'s' if nj != 1 else ''}"
        if npp:
            subject += f" + {npp} preprint{'s' if npp != 1 else ''}"
    else:
        bits = ["no new journal papers"]
        if npp:
            bits.append(f"{npp} preprint{'s' if npp != 1 else ''}")
        if note:
            bits.append("methods note")
        subject = f"Research Digest {date} — " + " · ".join(bits)
    print(json.dumps({"subject": subject, "html": out_html, "chars": len(body)}))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("json"); a.add_argument("--origin", default="daily")
    a.add_argument("--date", default=dt.date.today().isoformat()); a.add_argument("--out")
    e = sub.add_parser("email"); e.add_argument("json"); e.add_argument("--date", required=True)
    e.add_argument("--html", required=True); e.add_argument("--checked", default="")
    e.add_argument("--methods-note", default=None, help="JSON file with a methods note (empty-journal days)")
    sub.add_parser("rebuild"); sub.add_parser("stats")
    rt = sub.add_parser("retag"); rt.add_argument("--force", action="store_true")
    ex = sub.add_parser("export-site"); ex.add_argument("out")
    en = sub.add_parser("enrich"); en.add_argument("json")
    args = ap.parse_args()
    if args.cmd == "add":
        cmd_add(args.json, args.origin, args.date, args.out)
    elif args.cmd == "email":
        cmd_email(args.json, args.date, args.html, args.checked, args.methods_note)
    elif args.cmd == "retag":
        cmd_retag(args.force)
    elif args.cmd == "enrich":
        cmd_enrich(args.json)
    elif args.cmd == "export-site":
        cmd_export_site(args.out)
    elif args.cmd == "rebuild":
        recs = load_records(); backup(); save_records(recs); print(len(recs))
    elif args.cmd == "stats":
        recs = load_records()
        tc = Counter(t for r in recs for t in str(r.get("Topics", "")).split("; ") if t)
        print(json.dumps({"total": len(recs), "topics": tc, "journals": Counter(r.get("Journal") for r in recs)}, indent=1))


if __name__ == "__main__":
    main()
