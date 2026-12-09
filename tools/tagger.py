"""Controlled vocabularies and a rule-based fallback tagger.

Daily runs assign labels themselves (using the vocabularies below as the preferred
terms). The rules are used to backfill older records and to fill gaps.
"""
import re

VOCAB = {
    "methods": [
        ("Difference-in-differences", r"difference-in-difference|\bDiD\b|diff-in-diff"),
        ("Synthetic control", r"synthetic (control|difference)"),
        ("Event study", r"event[- ]stud"),
        ("Regression discontinuity", r"regression[- ]discontinuit|\bRDD?\b"),
        ("Instrumental variables", r"instrumental[- ]variable|\bIV\b|\b2SLS\b"),
        ("Natural / quasi-experiment", r"natural experiment|quasi-experiment|quasi-exogenous|exogenous variation"),
        ("Interrupted time series", r"interrupted time[- ]series"),
        ("RCT / field experiment", r"randomi[sz]ed|\bRCT\b|field experiment|cluster[- ]randomi"),
        ("Lab / survey experiment", r"lab(-in-the-field)? experiment|online experiment|survey experiment|vignette"),
        ("Panel / fixed effects", r"fixed[- ]effects|panel data"),
        ("GMM / dynamic panel", r"\bGMM\b|arellano|blundell|dynamic panel"),
        ("Cost-effectiveness analysis", r"cost-?effective|\bICERs?\b|\bQALY|cost-utility|economic evaluation|budget impact"),
        ("Decision / simulation model", r"markov|microsimulation|decision[- ]analytic|decision[- ]model|simulation model"),
        ("Discrete choice / conjoint", r"discrete[- ]choice|\bDCE\b|conjoint|stated[- ]preference|best-worst"),
        ("Structural model", r"structural (model|estimation|econometric)"),
        ("Theoretical model", r"theoretical model|game[- ]theor|\bwe model\b|builds a (theoretical )?model"),
        ("Machine learning", r"machine learning|random forest|causal forest|recursive partitioning|\bLASSO\b|neural net"),
        ("Cohort study", r"\bcohort"),
        ("Cross-sectional / survey", r"cross-sectional|\bsurvey\b"),
        ("Systematic / scoping review", r"systematic review|meta-analys|scoping review|umbrella review"),
        ("Qualitative / mixed methods", r"qualitative|semi-structured interview|focus group|mixed[- ]method"),
        ("Study protocol", r"\bprotocol\b"),
        ("Descriptive trends", r"\btrends?\b"),
    ],
    "countries": [
        ("United States", r"united states|\bU\.?S\.?\b(?! dollars)|\bUSA\b|american(?! indian)|medicare|medicaid|\bstates?\b medicaid|national \w+ survey|\bVA\b|\b(alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington state|west virginia|wisconsin|wyoming)\b|nationwide in the us|us states|\bstate medicaid|affordable care act|\bACA\b"),
        ("Taiwan", r"taiwan"), ("China", r"\bchina\b|chinese"), ("Japan", r"japan"), ("South Korea", r"korea"),
        ("Hong Kong", r"hong kong"), ("Singapore", r"singapore"), ("India", r"\bindia\b"), ("Bangladesh", r"bangladesh"),
        ("Pakistan", r"pakistan"), ("Indonesia", r"indonesia"), ("Vietnam", r"vietnam"), ("Thailand", r"thailand"),
        ("Philippines", r"philippine"), ("United Kingdom", r"united kingdom|\bUK\b|england|scotland|wales|\bNHS\b"),
        ("Canada", r"canad|ontario|alberta|quebec|british columbia"), ("Australia", r"australia"),
        ("New Zealand", r"new zealand"), ("Germany", r"german"), ("France", r"\bfrance\b|french"),
        ("Netherlands", r"netherlands|dutch"), ("Sweden", r"swed"), ("Denmark", r"denmark|danish"),
        ("Norway", r"norw"), ("Finland", r"finland|finnish"), ("Italy", r"\bital"), ("Spain", r"\bspain|spanish"),
        ("Switzerland", r"switzerland|swiss"), ("Türkiye", r"t[üu]rkiye|turkey|turkish"), ("Israel", r"israel"),
        ("Brazil", r"brazil"), ("Mexico", r"mexic"), ("Chile", r"\bchile"), ("Colombia", r"colombia"), ("Peru", r"\bperu\b"),
        ("Nigeria", r"nigeria"), ("Kenya", r"kenya"), ("Zambia", r"zambia"), ("Uganda", r"uganda"), ("Ghana", r"ghana"),
        ("South Africa", r"south africa"), ("Ethiopia", r"ethiopia"), ("Tanzania", r"tanzania"), ("Malawi", r"malawi"),
        ("Rwanda", r"rwanda"), ("LMICs (multi-country)", r"low- and middle-income|\bLMICs?\b|sub-saharan"),
        ("Multi-country", r"cross-country|\bOECD\b|\d+ countries|multinational"),
    ],
    "populations": [
        ("Older adults", r"older adult|elderly|aged (6[05]|50) (years )?(and|or) older|late[- ]life|retire|medicare beneficiar|nursing home|middle-aged and older"),
        ("Children & adolescents", r"\bchild|adolescen|\byouth|pediatric|paediatric|infant|newborn|neonat|school"),
        ("Women & maternal", r"\bwomen\b|maternal|pregnan|mother|postpartum|prenatal|birth outcome|obstetric"),
        ("Cancer patients & survivors", r"cancer|oncolog|chemotherap|tumou?r"),
        ("Low-income", r"low-income|poverty|\bpoor\b|medicaid|\bSNAP\b|welfare|public assistance|cash transfer|food insecur"),
        ("Racial & ethnic minorities", r"racial|ethnic|\bblack\b|hispanic|latin[oa]|asian american|indigenous|american indian|alaska native"),
        ("Sexual & gender minorities", r"\bLGBT|sexual minorit|gender minorit|transgender|sexual orientation"),
        ("People with disabilities", r"disabilit|disabled|autism"),
        ("Health workers & physicians", r"physician|\bnurses?\b|clinician|health workers?|workforce|\bproviders?\b|hospitalist"),
        ("Rural populations", r"\brural"),
        ("Veterans", r"veteran"),
        ("Immigrants & refugees", r"immigra|refugee|migrant"),
        ("Workers & labor force", r"\bworkers\b|employ|labou?r (market|force|supply)"),
        ("Chronic disease patients", r"diabet|chronic|multimorbid|hypertens|dialysis|kidney|heart failure|COPD|HIV"),
        ("People with mental illness", r"mental illness|serious mental|depress|psychiatric patient|substance use disorder|opioid use disorder"),
    ],
    "data_sources": [
        ("Medicare data", r"medicare (claims|data|beneficiar|advantage|part)|medicare\b"),
        ("Medicaid data", r"medicaid"),
        ("Commercial claims", r"commercial(ly)? (insur|claims)|marketscan|optum|private insur\w* claims|health care cost institute"),
        ("Taiwan NHI database", r"NHIRD|national health insurance research|taiwan[^.]{0,40}(NHI|national health insurance)"),
        ("BRFSS", r"\bBRFSS\b|behavioral risk factor surveillance"),
        ("NHIS", r"\bNHIS\b|national health interview survey"),
        ("MEPS", r"\bMEPS\b|medical expenditure panel"),
        ("NHANES", r"\bNHANES\b"),
        ("HRS", r"\bHRS\b|health and retirement study"),
        ("PSID", r"\bPSID\b|panel study of income dynamics"),
        ("ACS / Census", r"american community survey|\bACS\b|census"),
        ("CPS", r"current population survey|\bCPS\b"),
        ("Vital statistics / birth records", r"birth certificate|natality|vital statistic|death certificate|\bCDC WONDER\b"),
        ("EHR data", r"electronic health record|\bEHRs?\b|epic cosmos"),
        ("Cancer registry", r"\bSEER\b|cancer registr"),
        ("All of Us", r"all of us research"),
        ("UK Biobank", r"uk biobank"),
        ("Hospital discharge / admin data", r"discharge data|administrative (data|records)|register data|registry data|population-based"),
        ("Primary survey / trial data", r"\bwe (surveyed|conducted a survey)|trial data|enrolled|participants were randomi"),
    ],
    "hsr": [
        ("Access", r"\baccess\b|barrier|availability|wait(ing)? time|closure|travel distance|shortage"),
        ("Utilization", r"utiliz|uptake|\bvisits?\b|admission|hospitali[sz]ation|use of (care|services)|service use|prescribing"),
        ("Cost & spending", r"\bcosts?\b|spending|expenditure|\bprices?\b|debt|out-of-pocket|financial (burden|toxicity)|affordab"),
        ("Quality & safety", r"\bquality|\bsafety|adverse event|readmission|medical error|guideline|low-value|appropriate"),
        ("Health outcomes", r"mortality|outcomes?\b|survival|morbidity|incidence|life expectancy|well-?being"),
        ("Insurance & financing", r"insurance|coverage|cost[- ]sharing|premium|uninsur|expansion|marketplace"),
        ("Payment & reimbursement", r"payment|reimburs|\bfees?\b|pay-for-performance|capitation|bundled|incentive"),
        ("Workforce", r"workforce|physician supply|\bnurses?\b|burnout|turnover|licens|health workers?|staffing"),
        ("Delivery & organization", r"private equity|ownership|consolidat|merger|integration|delivery system|care model|for-profit|hospital (closure|market)"),
        ("Prevention & screening", r"screen|prevent|vaccin|immuni[sz]"),
        ("Equity", r"disparit|inequal|inequit|\bequity\b"),
        ("Pharmaceuticals", r"\bdrugs?\b|prescription|pharma|generic|opioid|medication"),
        ("Policy evaluation", r"\bpolicy|reform|\blaws?\b|mandate|program(me)? (effect|evaluation)|regulation"),
        ("Digital health", r"tele|digital|online|virtual|mhealth|\bapp\b"),
    ],
}

FIELDS = list(VOCAB.keys())
LABELS = {"methods": "Methods", "countries": "Countries", "populations": "Populations",
          "data_sources": "Data Sources", "hsr": "HSR Dimensions"}


def rule_tags(text):
    out = {}
    for field, rules in VOCAB.items():
        hits = []
        for name, pat in rules:
            m = re.search(pat, text, re.I)
            if m:
                hits.append((m.start(), name))
        hits.sort()
        out[field] = [h[1] for h in hits]
    # drop "Descriptive trends" when a causal design was found
    if len(out["methods"]) > 1 and "Descriptive trends" in out["methods"]:
        out["methods"].remove("Descriptive trends")
    return out


def canonical(field, value):
    """Map a free-text label to the vocabulary term when one matches; otherwise keep it."""
    v = (value or "").strip()
    if not v:
        return ""
    for name, pat in VOCAB.get(field, []):
        if v.lower() == name.lower():
            return name
    for name, pat in VOCAB.get(field, []):
        if re.search(pat, v, re.I):
            return name
    return v
