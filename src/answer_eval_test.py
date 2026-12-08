import argparse, glob, json, re, string, time, platform
from collections import Counter
import pandas as pd

QWEN = "results/visual_baseline/qwen_test_500_seed271_checkpoint.json"
METHODS = ["BM25-LINE", "LGBM-TEXT", "LGBM-LAYOUT"]

def normalize(s):
    s = str(s).lower()
    s = "".join(ch if ch not in string.punctuation else " " for ch in s)
    s = re.sub(r"\b(a|an|the)\b", " ", s)
    return " ".join(s.split())

def em(pred, golds):
    return float(any(normalize(pred) == normalize(g) for g in golds))

def f1(pred, golds):
    best = 0.0
    p = normalize(pred).split()
    for g in golds:
        g = normalize(g).split()
        common = sum((Counter(p) & Counter(g)).values())
        if not p or not g or common == 0:
            continue
        prec, rec = common / len(p), common / len(g)
        best = max(best, 2 * prec * rec / (prec + rec))
    return best

def lev(a, b):
    d = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, d[0] = d[0], i
        for j, cb in enumerate(b, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (ca != cb))
    return d[-1]

def anls(pred, golds, tau=0.5):
    best = 0.0
    p = " ".join(str(pred).lower().split())
    for g in golds:
        g = " ".join(str(g).lower().split())
        nl = lev(p, g) / max(len(p), len(g), 1)
        best = max(best, 1 - nl if nl < tau else 0.0)
    return best

def score(rows):
    n = len(rows)
    return {"EM": sum(em(r["prediction"], r["answers"]) for r in rows) / n,
            "F1": sum(f1(r["prediction"], r["answers"]) for r in rows) / n,
            "ANLS": sum(anls(r["prediction"], r["answers"]) for r in rows) / n, "N": n}


ap = argparse.ArgumentParser()
ap.add_argument("--reader", default="deepset/roberta-base-squad2", help="HF extractive QA model or 'first-line'")
ap.add_argument("--top-k", type=int, default=5)
ap.add_argument("--out-dir", default="results/answer_eval")
a = ap.parse_args()
import os; os.makedirs(a.out_dir, exist_ok=True)

qwen = json.load(open(QWEN))
qa = {q["questionId"]: q for q in qwen}
ids = [q["questionId"] for q in qwen]

if a.reader != "first-line":
    import torch
    from transformers import AutoTokenizer, AutoModelForQuestionAnswering
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(a.reader)
    mdl = AutoModelForQuestionAnswering.from_pretrained(a.reader).to(dev).eval()

    def read(question, context, max_answer_tokens=30):
        enc = tok(question, context, truncation="only_second", max_length=512,
                  return_offsets_mapping=True, return_tensors="pt")
        offsets = enc.pop("offset_mapping")[0].tolist()
        seq_ids = enc.sequence_ids(0)
        with torch.no_grad():
            out = mdl(**{k: v.to(dev) for k, v in enc.items()})
        start, end = out.start_logits[0].cpu(), out.end_logits[0].cpu()
        ctx = [i for i, s in enumerate(seq_ids) if s == 1]
        if not ctx:
            return ""
        best, span = -1e9, (ctx[0], ctx[0])
        top_s = sorted(ctx, key=lambda i: -start[i])[:20]
        top_e = sorted(ctx, key=lambda i: -end[i])[:20]
        for i in top_s:
            for j in top_e:
                if i <= j < i + max_answer_tokens and start[i] + end[j] > best:
                    best, span = float(start[i] + end[j]), (i, j)
        return context[offsets[span[0]][0]:offsets[span[1]][1]].strip()

table = []
qwen_rows = [{"question_id": q, "prediction": qa[q]["prediction"], "answers": qa[q]["answers"]} for q in ids]
table.append({"method_id": "QWEN-VL-3B (image)", "input": "page image", **score(qwen_rows)})
json.dump(qwen_rows, open(f"{a.out_dir}/QWEN_test500_answers.json", "w"), indent=1)

for m in METHODS:
    t = pd.read_csv(glob.glob(f"results/eval/{m}_test_*_top10.csv")[0])
    t = t[t.question_id.isin(ids) & (t["rank"] <= a.top_k)].sort_values(["question_id", "rank"])
    ctx = t.groupby("question_id")["text"].apply(lambda s: "\n".join(map(str, s)))
    rows, t0 = [], time.time()
    for q in ids:
        c = ctx.get(q, "")
        if not c:
            pred = ""
        elif a.reader == "first-line":
            pred = c.split("\n")[0]
        else:
            pred = read(qa[q]["question"], c)
        rows.append({"question_id": q, "prediction": pred, "answers": qa[q]["answers"], "context": c})
    secs = time.time() - t0
    table.append({"method_id": m, "input": f"top-{a.top_k} lines", **score(rows), "reader_seconds": round(secs, 1)})
    json.dump(rows, open(f"{a.out_dir}/{m}_test500_top{a.top_k}_answers.json", "w"), indent=1)

tab = pd.DataFrame(table)
tag = "firstline" if a.reader == "first-line" else f"top{a.top_k}"
tab.to_csv(f"{a.out_dir}/answer_table_test500_{tag}.csv", index=False)
json.dump({"reader": a.reader, "top_k": a.top_k, "question_source": QWEN, "N": len(ids),
           "python": platform.python_version(), "table": table},
          open(f"{a.out_dir}/answer_table_test500_{tag}.json", "w"), indent=2)
print(tab.round(4).to_string(index=False))
