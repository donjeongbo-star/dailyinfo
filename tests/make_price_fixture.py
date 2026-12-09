"""드라이런용: 날짜별로 조금씩 다른 가격 샘플 생성."""
import json, random, sys
import yaml
day = int(sys.argv[1]); random.seed(day)
cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
out = {}
for it in cfg["prices"]:
    base = it["min_price"] * 1.4
    drift = 1 - (0.12 if (day > 12 and it["id"] in ("humidifier", "shin-ramen-40")) else 0)
    rows = []
    for k in range(5):
        p = int(base * drift * random.uniform(0.95, 1.08) / 10) * 10
        rows.append({"title": f"<b>{it['must'][0]}</b> {it['name']} 정품 {k}", "lprice": str(p), "mallName": f"샘플몰{k}", "link": "https://search.shopping.naver.com", "productType": "1"})
    rows.append({"title": f"{it['must'][0]} 부품 {it['exclude'][0] if it['exclude'] else ''}", "lprice": "1000", "mallName": "x", "link": "", "productType": "1"})
    out[it["id"]] = rows
json.dump(out, open("fixtures/prices.json", "w"), ensure_ascii=False)
