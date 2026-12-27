"""Generate original, synthetic PDF and matching/malformed Docling-shaped JSON.
Requires reportlab and Pillow ONLY for regeneration, not the audit.
"""
from pathlib import Path
import copy
import json
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

DIR = Path(__file__).parent / "examples"
DIR.mkdir(exist_ok=True)
body1 = "A synthetic specimen record contains six independent observations."
body2 = "The report contains seven measurements with distinct numerical values 12 18 24."
cells5 = ["Group","Value","Control","12","Treatment","18"]
ocr3 = "SYNTHETIC RASTER PAGE"
c = Canvas(str(DIR / "synthetic.pdf"), pagesize=(612,792), invariant=1)
for line in (body1,body2):
    c.drawString(50,730,line)
    c.showPage()
img = Image.new("RGB",(700,220),"white")
d = ImageDraw.Draw(img)
d.rectangle((20,20,680,200),outline="black",width=5)
d.text((45,90),ocr3,fill="black")
c.drawImage(ImageReader(img),50,560,width=500,height=155)
c.showPage()
c.showPage()
for i,s in enumerate(cells5):
    c.drawString(50+200*(i%2),730-35*(i//2),s)
c.showPage()
c.save()

def prov(page,text):
    return [{"page_no":page,"bbox":{"l":0,"t":792,"r":612,"b":0,"coord_origin":"BOTTOMLEFT"},"charspan":[0,len(text)]}]

def record(i,p,text):
    return {"self_ref":f"#/texts/{i}","parent":{"$ref":"#/body"},"children":[],
            "content_layer":"body","label":"text","text":text,"orig":text,"prov":prov(p,text)}

good={"schema_name":"DoclingDocument","version":"1.0.0","name":"synthetic",
      "pages":{str(i):{"page_no":i,"size":{"width":612,"height":792}} for i in range(1,6)},
      "body":{"self_ref":"#/body","children":[{"$ref":f"#/texts/{i}"} for i in range(3)]+[{"$ref":"#/tables/0"}]},
      "furniture":{"self_ref":"#/furniture","children":[]},
      "texts":[record(0,1,body1),record(1,2,body2),record(2,3,ocr3)],
      "tables":[{"self_ref":"#/tables/0","parent":{"$ref":"#/body"},"children":[],
                 "label":"table","content_layer":"body","prov":prov(5," ".join(cells5)),
                 "data":{"num_rows":3,"num_cols":2,"table_cells":[{"text":s,
                 "start_row_offset_idx":i//2,"end_row_offset_idx":i//2+1,
                 "start_col_offset_idx":i%2,"end_col_offset_idx":i%2+1,
                 "row_span":1,"col_span":1,"column_header":i<2,"row_header":False}
                 for i,s in enumerate(cells5)]}}],
      "pictures":[],"groups":[]}
bad=copy.deepcopy(good)
bad["texts"][1]["text"]="The report"
# Keep the actual text fixture unlinked to simulate a graph/export loss.
bad["body"]["children"].remove({"$ref":"#/texts/2"})
missing=copy.deepcopy(bad)
del missing["pages"]["3"]
for name, doc in (("complete",good),("loss",bad),("missing",missing)):
    (DIR/f"{name}.json").write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8")
