#!/usr/bin/env python3
"""Add the publisher's original abstract to items that are openly licensed (Creative Commons).

Usage:  python3 fetch_abstracts.py items.json [--out items.json]

Reads a JSON list of dicts with "doi" (and ideally "journal"), and for each one looks up
Europe PMC and Crossref. When the article carries a Creative Commons license, or the journal
publishes everything open access under CC licenses, it sets
    "abstract": <raw abstract text from the API, unedited>
    "license":  e.g. "CC BY 4.0" / "CC BY-NC" / "CC license (open-access journal)"
    "abstract_source": "Europe PMC" | "Crossref"
Otherwise it leaves "abstract" empty and sets "license" to "". Nothing is ever paraphrased here:
the abstract text is copied exactly as the API returns it (tags are cleaned later by digest_db.py).
Prints a one-line JSON report. Network failures never crash the script.
"""
import json, re, sys, time, urllib.error, urllib.parse, urllib.request

UA = "research-digest/1.0 (personal literature alert)"
FULL_OA_CC = {"jama network open", "jama health forum", "bmj open", "bmj global health",
              "bmj public health", "bmj medicine", "bmj mental health",
              "lancet public health", "the lancet public health", "ssm - population health"}


def get_json(url, tries=2, timeout=25):
    err = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
        except Exception as e:
            err = e
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(str(err))


def fmt_cc(s):
    """'cc by-nc' / creativecommons URL -> 'CC BY-NC 4.0'."""
    s = str(s or "").lower()
    m = re.search(r"creativecommons\.org/(?:licenses|publicdomain)/([a-z\-]+)/?([\d.]+)?", s)
    if m:
        kind, ver = m.group(1), m.group(2)
        if kind == "zero":
            return "CC0"
        return ("CC " + kind.upper() + (f" {ver}" if ver else "")).strip()
    m = re.match(r"^\s*cc[\s\-_]*(0|by(?:[\s\-_]*(?:nc|sa|nd))*)\s*([\d.]+)?", s)
    if m:
        kind = re.sub(r"[\s_\-]+", "-", m.group(1)).upper()
        return ("CC0" if kind == "0" else "CC " + kind) + (f" {m.group(2)}" if m.group(2) else "")
    return ""


def europepmc(doi):
    q = urllib.parse.quote(f'DOI:"{doi}"')
    d = get_json(tries=2, timeout=60, url=f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={q}&resultType=core&format=json")
    res = ((d or {}).get("resultList") or {}).get("result") or []
    for r in res:
        if str(r.get("doi", "")).lower() == doi.lower():
            return r.get("abstractText") or "", fmt_cc(r.get("license"))
    return "", ""


def crossref(doi):
    d = get_json("https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="/"))
    m = (d or {}).get("message") or {}
    lic = ""
    for l in m.get("license") or []:
        lic = fmt_cc(l.get("URL")) or lic
        if lic and l.get("content-version") in ("vor", "unspecified"):
            break
    return m.get("abstract") or "", lic


def main():
    path = sys.argv[1]
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else path
    items = json.load(open(path, encoding="utf-8"))
    rep = {"items": len(items), "with_abstract": 0, "not_cc": 0, "not_found": 0, "errors": []}
    for it in items:
        doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", str(it.get("doi") or "").strip().lower())
        it.setdefault("abstract", ""); it.setdefault("license", "")
        if not doi or (it.get("abstract") and it.get("license")):
            continue
        abs_, lic, src = "", "", ""
        jn = str(it.get("journal", "")).strip().lower()
        oa_journal = jn in FULL_OA_CC or jn.startswith("jmir") or jn == "journal of medical internet research"
        try:  # Crossref first: fast, and carries most publishers' abstracts and license URLs
            a, l = crossref(doi)
            abs_, lic, src = a, l, ("Crossref" if a else "")
        except Exception as e:
            rep["errors"].append(f"crossref {doi}: {e}"[:160])
        if not (abs_ and (lic or oa_journal)):
            try:  # Europe PMC: PubMed-indexed abstracts and article-level CC licenses
                a, l = europepmc(doi)
                if a and (l or not abs_):
                    abs_, src = a, "Europe PMC"
                lic = lic or l
            except Exception as e:
                rep["errors"].append(f"europepmc {doi}: {e}"[:160])
        if abs_ and not lic and oa_journal:
            lic = "CC license (open-access journal)"
        if abs_ and lic:
            it["abstract"], it["license"], it["abstract_source"] = abs_, lic, src
            rep["with_abstract"] += 1
        else:
            it["abstract"], it["license"] = "", ""
            rep["not_cc" if abs_ else "not_found"] += 1
        time.sleep(0.2)
        json.dump(items, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(items, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(rep))


if __name__ == "__main__":
    main()
