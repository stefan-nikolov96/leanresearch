import json,pathlib
for f in pathlib.Path("library").glob("*.json"):
 d=json.loads(f.read_text())
 print(d["query"],[(h["rank"],h["formal_name"]) for h in d["hits"]])
 for h in d["hits"]:
  if h["formal_name"].endswith(("abs_add_le","abs_sum_le_sum_abs","abs_add_le_iff","abs_add_le_abs_add_abs")):
   print(h['type'],d["version"])
