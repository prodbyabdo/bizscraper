import pandas as pd, sys, re
f = sys.argv[1]
x = pd.ExcelFile(f); print("sheets", x.sheet_names)
d = pd.read_excel(f, sheet_name="Leads", dtype=str)
print("rows", len(d)); print("cols", list(d.columns))
for c in d.columns: print(f"  {c}: {d[c].notna().sum()}")
k = d["Company Name"].str.lower().str.strip() + "|" + d["Company Phone"].fillna("").str.replace(r"\D","",regex=True)
has = d["Company Phone"].notna()
print("dup name+phone", k[has].duplicated().sum())
for c in ["Sector","City"] if "City" in d.columns else ["Sector"]: print(d[c].value_counts().to_dict())
em = d["Company Email"].dropna(); print("bad emails", (~em.str.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")).sum())
for c in d.columns:
  if "status" in c.lower() or "verif" in c.lower(): print("VERIF COL", c)
ol = d.get("Owner LinkedIn")
if ol is not None: print("foreign owner LI", ol.dropna().str.contains(r"://(?!www\.|eg\.)[a-z]{2}\.linkedin", regex=True).sum())
