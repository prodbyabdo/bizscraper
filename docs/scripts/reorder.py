import sys, pandas as pd, xlsxwriter
src, dst = sys.argv[1], sys.argv[2]
sheets = pd.read_excel(src, sheet_name=None, dtype=str)
df = sheets["Leads"].fillna("")
first = ["Company Name","Sector","Company Email","Company Phone","Company Address","Facebook"]
rest = [c for c in df.columns if c not in first and c != "Owner Phone"]
rest.sort(key=lambda c: -(df[c] != "").mean())
order = first + rest + ["Owner Phone"]
df = df[order]
wb = xlsxwriter.Workbook(dst, {"strings_to_urls": False})
hdr = wb.add_format({"bold": True, "bg_color": "#DDEBF7", "border": 1})
link = wb.add_format({"font_color": "blue", "underline": 1})
ws = wb.add_worksheet("Leads")
urlcols = {i for i,c in enumerate(order) if c in ("Company Website","Facebook","Company LinkedIn","Owner LinkedIn")}
links = 0
for j,c in enumerate(order): ws.write(0,j,c,hdr)
for i,row in enumerate(df.itertuples(index=False), start=1):
    for j,v in enumerate(row):
        if not v: continue
        if j in urlcols and v.startswith("http") and links < 65000 and len(v) < 2000:
            ws.write_url(i,j,v,link,v); links += 1
        else:
            ws.write_string(i,j,v)
ws.freeze_panes(1,1); ws.autofilter(0,0,len(df),len(order)-1)
for j,c in enumerate(order): ws.set_column(j,j,min(45,max(12,len(c)+2)))
for name, s in sheets.items():
    if name == "Leads": continue
    w = wb.add_worksheet(name[:31]); s = s.fillna("")
    for j,c in enumerate(s.columns): w.write(0,j,str(c),hdr)
    for i,row in enumerate(s.itertuples(index=False), start=1):
        for j,v in enumerate(row): w.write_string(i,j,str(v))
    w.set_column(0,len(s.columns)-1,22)
wb.close()
print(len(df), "rows; links", links); print(order)
