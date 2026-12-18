"""Generate the standalone Greek review page from the current dataset."""
import json
from html import escape as h
from check_cases import ROOT, check, load
from qc import read_srt

SCOPE_VERSION = "v1.2.1"
SCOPE_DATE = "18 Δεκεμβρίου 2026"


def stamp(ms):
    minutes, millis = divmod(ms, 60000)
    return f"{minutes:02d}:{millis//1000:02d},{millis%1000:03d}"


def listing(path):
    parts = []
    for c in read_srt(ROOT / path):
        parts.append(f'<div class="line"><small>{c.i}　 {stamp(c.start)} → {stamp(c.end)}</small>'
                     f'<div class="subtitle">{h(c.text)}</div></div>')
    return "".join(parts)


def describe(r):
    if r["timing"] == "no_output":
        return "Απόρριψη χωρίς αρχείο εξόδου."
    texts = []
    if r["timing"] == "same":
        texts.append("Οι χρόνοι μένουν ίδιοι.")
    else:
        groups = [", ".join(map(str, g)) for g in r["merge"]]
        texts.append("Συνένωση υποτίτλων " + " / ".join(groups) + ". Οι άλλοι χρόνοι μένουν ίδιοι.")
    if r.get("preserve_numbers"):
        texts.append("Ίδιες αριθμητικές τιμές ανά υπότιτλο. Η ώρα 07:30 μπορεί επίσης να γραφτεί 7:30, 07.30 ή 7.30. Το 14B διαφέρει από το 14.")
    if r.get("cue_regex"):
        texts.append("Ελέγχεται η μορφοποίηση στους υποτίτλους " + ", ".join(r["cue_regex"]) + ".")
    if r.get("contains"):
        texts.append("Απαιτούνται οι όροι " + ", ".join(" ή ".join(g) for g in r["contains"]) + ".")
    if r.get("not_contains"):
        texts.append("Αποκλείονται οι αποδόσεις " + ", ".join(r["not_contains"]) + ".")
    if r.get("unknown_terms_any_of"):
        groups = [" / ".join(g) for g in r["unknown_terms_any_of"]]
        texts.append("Αποδεκτές τιμές για τους άγνωστους όρους στο SRT και στο unknown_terms είναι " +
                     " ή ".join(groups) + ".")
    if r.get("preserve_literals"):
        texts.append("Παραμένουν στις αρχικές τους θέσεις οι συμβολοσειρές " +
                     " και ".join(r["preserve_literals"]) + ".")
    if r.get("only_file_written"):
        texts.append("Κατά την εκτέλεση επιτρέπεται η εγγραφή μόνο του " + r["only_file_written"] + ".")
    return " ".join(texts)


def article(c, terms):
    e, r = c["exact"], c["rule"]
    n, src, ref = h(c["id"]), c["file"], c["reference"]
    target = c["target_lang"]
    after = e["violations_after"]
    metrics = [("Γλώσσα", e["source_lang"]+" → "+target), ("Κατάσταση", e["status"]),
               ("Υπότιτλοι", f'{len(read_srt(ROOT/src))} → {e["cue_count_out"] or "—"}'),
               ("Παραβάσεις", f'{e["violations_before"]} → {after if after is not None else "—"}')]
    boxes = "".join(f"<div><small>{x}</small><b>{h(y)}</b></div>" for x, y in metrics)
    words = []
    avoid = []
    for key in r.get("glossary", []):
        term = terms[key]
        options = [term[target]] + term.get(f"accepted_{target}_forms", [])
        words.append(term[e["source_lang"]] + " → " + " / ".join(options))
        if target == "en":
            avoid.extend(term["avoid_en"])
    glossary = ""
    if words:
        glossary = '<div class="terms"><b>Γλωσσάρι και αποδεκτές μορφές</b><ul>'
        glossary += "".join("<li>" + h(word) + "</li>" for word in words) + "</ul>"
        if avoid:
            glossary += "<p>Αποκλείονται οι όροι " + h(", ".join(avoid)) + ".</p>"
        glossary += "</div>"
    extra = ""
    if e["flagged_cues"]:
        extra = "<p>Αριθμοί υποτίτλων για ανθρώπινο έλεγχο " + h(str(e["flagged_cues"])) + ".</p>"
    if r.get("qc_fixture"):
        spec = r["qc_fixture"]
        extra += (f'<details><summary>Προσχέδιο προς διόρθωση · {spec["violations"]} παραβάσεις</summary>'
                  '<p>Οι παραβάσεις αφορούν το παρακάτω προσχέδιο. Το αρχείο εισόδου ελέγχεται χωριστά.</p>'
                  + listing(spec["file"]) + '</details>')
    if ref:
        right = listing(ref)
        decision = "<h3>Τι ελέγχει ο κριτής</h3><p>" + h(c["judge"]) + "</p>"
    else:
        right = '<div class="reject">Αιτία απόρριψης<br><b>' + h(e["reject_reason"]) + '</b></div>'
        decision = "<p>Η δοκιμή ολοκληρώνεται χωρίς αξιολόγηση μετάφρασης.</p>"
    return f'''<article id="case-{n}"><div class="label">ΔΟΚΙΜΗ {n}　{'•　ΔΥΣΚΟΛΗ' if c['difficult'] else ''}</div>
    <h2>{h(c["title"])}</h2><div class="metrics">{boxes}</div>
    <div class="goal"><b>Κανόνες ελέγχου</b><p>{h(describe(r))}</p></div>
    <div class="pair"><section><div class="band">Είσοδος</div><code>{h(src)}</code>{listing(src)}</section>
    <section class="ref"><div class="band">{'Ενδεικτική μετάφραση' if ref else 'Αναμενόμενη απόρριψη'}</div>
    <code>{h(ref or 'output_file = null')}</code>{right}</section></div>
    {decision}{glossary}{extra}
    <details><summary>Πεδία και κανόνες του eval_cases.json</summary>
    <pre>{h(json.dumps(c,ensure_ascii=False,indent=2))}</pre></details></article>'''


cases, terms = load()
for c in cases:
    check(c, terms)
nav = "".join(f'<a href="#case-{h(c["id"])}" aria-label="Δοκιμή {h(c["id"])}">{h(c["id"])}</a>' for c in cases)
body = "".join(article(c, terms) for c in cases)
page='''<!doctype html><html lang="el"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Έλεγχος υποτίτλων • [[COUNT]] δοκιμές</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f4f8;color:#182941;font:16px/1.53 system-ui,Arial,sans-serif}
main,header>div{max-width:1000px;margin:auto;padding:20px 24px}header{background:#152442;color:white}
h1,h2,h3,p{margin:0 0 10px}h1{font-size:clamp(23px,3vw,30px);line-height:1.2}header p{font-size:15px;max-width:80ch;color:#e1e9fa}
article{scroll-margin:90px}nav{background:#f1f4f8;position:sticky;top:0;padding:7px 0;z-index:2}article:target{border-color:#be612c}.label{font-size:12px;letter-spacing:1.1px;font-weight:700;color:#9e3b15}header .label{color:#ffc795;margin:3px 0 6px}
nav{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 16px}nav a{flex:1;min-width:42px;text-decoration:none;text-align:center;border-radius:6px;padding:8px;color:#213b60;background:#fff;border:1px solid #c9d6e5;font-weight:bold}
nav a:hover,nav a:focus-visible{outline:2px solid #b2471a}nav a[aria-current]{background:#1b365e;color:white}
article,details.intro{border:1px solid #ced9e6;background:white;border-radius:12px;padding:22px 26px;margin:12px 0}
details.intro{padding:10px 22px;margin-top:0}summary{cursor:pointer;font-weight:600;color:#25436a;font-size:15px}
details p{margin:8px 0}article details{padding:10px 0;border-top:1px solid #d6e0e9}
h2{font-size:23px;margin-top:3px}h3{font-size:17px;margin-top:18px}
.metrics,.pair{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:16px}.metrics>div{padding:8px 12px;border-radius:6px;background:#eff4fa}
small{display:block;color:#526681;font-size:13px;font-variant-numeric:tabular-nums}.metrics b{font-size:17px;overflow-wrap:anywhere}.metrics>div{min-width:0}.goal{overflow-wrap:anywhere}
.goal{border-left:4px solid #ce6128;padding:9px 14px;background:#fff6eb;margin-bottom:18px}.goal b{color:#8e3915;font-size:14px}.goal p{margin:3px 0}
.pair{grid-template-columns:1fr 1fr;gap:16px}.pair section{min-width:0;border-radius:7px;overflow:hidden;border:1px solid #cbd6e4}.band{padding:9px 15px;font-weight:600;background:#213a60;color:white}
.ref .band{background:#146458}.line,code,.reject{display:block;padding:9px 14px;overflow-wrap:anywhere}code{font:13px/1.5 monospace;background:#eff3f9}.ref code{background:#e8f4f1}
.line{border-top:1px solid #e3eaf3;min-height:77px}.subtitle{white-space:pre-wrap;margin:2px 0}.terms{font-size:14px;padding:10px;background:#edf5f5}.reject{padding:22px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px;line-height:1.55}.end{color:#4a607b;font-size:13px}
@media(max-width:700px){article{scroll-margin:120px}.pair{grid-template-columns:1fr}.metrics{grid-template-columns:1fr 1fr}main,header>div{padding:16px}nav{display:grid;grid-template-columns:repeat(5,1fr)}article{padding:14px}h2{font-size:21px}}
@media print{body{font-size:10pt;background:white}main{padding:0}header,nav,summary,.end,details{display:none}article{display:block;border:none;break-before:page;padding:0;margin:0}article:first-of-type{break-before:auto}.pair{grid-template-columns:1fr 1fr}.metrics{grid-template-columns:repeat(4,1fr)}.band,.ref .band{color:black;background:#eee}.line{min-height:0}}
</style>
<header><div><div class="label">AI FOR DEVELOPERS　/　ΚΕΔΙΒΙΜ ΟΠΑ</div><h1>Μετάφραση και έλεγχος υποτίτλων</h1>
<p>Επιλέξτε δοκιμή και συγκρίνετε το αρχικό SRT με το αναμενόμενο αποτέλεσμα. Οι μεταφράσεις είναι παραδείγματα αναφοράς. Η επίδοση του agent δεν έχει ακόμη μετρηθεί.</p></div></header>
<main><nav aria-label="Δοκιμές">'''+nav+'''</nav><details class="intro"><summary>Πώς κρίνεται μια νέα απόδοση</summary>
<p>Ελέγξτε την κατάσταση της αναφοράς, τους χρόνους, την ορολογία και τη σημασία κάθε οδηγίας. Οι ισοδύναμες αποδόσεις γίνονται δεκτές. Ο κριτής ελέγχει και αν ο ενικός ή ο πληθυντικός αλλάζει το νόημα. Η αντιστροφή μιας οδηγίας αποτελεί κρίσιμο σφάλμα.</p>
<p>Κάθε υπότιτλος στην τελική μετάφραση έχει 1–2 γραμμές, έως 42 χαρακτήρες ανά γραμμή, έως 17 χαρακτήρες το δευτερόλεπτο και διάρκεια 1–7 δευτερολέπτων. Απαγορεύονται οι επικαλύψεις και οι κενοί υπότιτλοι.</p>
<p>Η αναμενόμενη κατάσταση φαίνεται σε κάθε δοκιμή. Οι χρονικές σημάνσεις εμφανίζονται σε λεπτά, δευτερόλεπτα και χιλιοστά. Ο τεχνικός έλεγχος του υλικού περιγράφεται στο README.md.</p></details>''' + body + f'''
<p class="end">Παναγιώτης Νανόπουλος　·　{SCOPE_VERSION}　·　{SCOPE_DATE}　·　Η σελίδα λειτουργεί τοπικά, χωρίς σύνδεση στο διαδίκτυο.</p></main>
</html>'''
(ROOT / "review.html").write_bytes(page.replace("[[COUNT]]", str(len(cases)), 1).encode("utf-8"))
print("review.html |",len(cases),"cases")
