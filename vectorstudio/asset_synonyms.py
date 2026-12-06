"""Deterministic bilingual biomedical keyword expansion, no network or embedding claims."""
import re,unicodedata

# Separate concepts deliberately: microglia is not a synonym for macrophage.
CONCEPTS=(
("小胶质细胞","microglia","microglial"),
("星形胶质细胞","astrocyte","astroglia"),
("少突胶质细胞","oligodendrocyte"),
("神经元","neuron","neuronal"),
("巨噬细胞","macrophage"),
("单核细胞","monocyte"),
("中性粒细胞","neutrophil"),
("树突状细胞","dendritic cell","dendritic cells"),
("淋巴细胞","lymphocyte"),
("T细胞","t cell","t-cell","t lymphocyte"),
("B细胞","b cell","b-cell","b lymphocyte"),
("自然杀伤细胞","natural killer cell","nk cell"),
("线粒体","mitochondria","mitochondrion","mitochondrial"),
("溶酶体","lysosome","lysosomal"),
("内质网","endoplasmic reticulum","er membrane"),
("高尔基体","golgi","golgi apparatus"),
("细胞核","nucleus","cell nucleus","nuclei"),
("细胞膜","cell membrane","plasma membrane"),
("磷脂双分子层","lipid bilayer","phospholipid bilayer"),
("脂滴","lipid droplet"),
("胆固醇","cholesterol"),
("核糖体","ribosome"),
("细胞外囊泡","extracellular vesicle"),
("外泌体","exosome"),
("血脑屏障","blood brain barrier","blood-brain barrier","bbb"),
("离子通道","ion channel"),
("膜受体","membrane receptor","transmembrane receptor"),
("抗体","antibody","immunoglobulin"),
("小鼠","mouse","mice","mus musculus","murine"),
("大鼠","rat","rattus norvegicus"),
("斑马鱼","zebrafish","danio rerio"),
("脑","brain","cerebrum"),
("海马","hippocampus","hippocampal"),
("肺","lung","pulmonary"),
("肾","kidney","renal"),
("心脏","heart","cardiac"),
("肝","liver","hepatic"),
("血管","blood vessel","vasculature"),
("内皮细胞","endothelial cell","endothelium"),
("上皮细胞","epithelial cell","epithelium"),
("成纤维细胞","fibroblast"),
("血小板","platelet","thrombocyte"),
("红细胞","erythrocyte","red blood cell"),
("细菌","bacteria","bacterium"),
("病毒","virus","virion"),
("细胞凋亡","apoptosis","apoptotic"),
("自噬","autophagy","autophagosome"),
("铁死亡","ferroptosis"),
("氧化应激","oxidative stress"),
("糖酵解","glycolysis","glycolytic"),
("缺血","ischemia","ischaemia","ischemic"),
("注射器","syringe"),
("显微镜","microscope"),
("流式细胞术","flow cytometry","flow cytometer"),
("蛋白质印迹","western blot","immunoblot"),
("聚合酶链反应","pcr","polymerase chain reaction"),
("培养皿","petri dish","culture dish"),
("离心机","centrifuge"),
("移液器","pipette","micropipette"),
("试管","test tube"),
("激活","activation","activate"),
("抑制","inhibition","inhibit"),
("磷酸化","phosphorylation","phosphorylated"),
("脱氧核糖核酸","dna"),
("核糖核酸","rna"),
)
def norm(s):
    return unicodedata.normalize("NFKC",s).casefold().strip()

ALIASES={norm(a):tuple(dict.fromkeys(norm(v) for v in group)) for group in CONCEPTS for a in group}
PHRASES=sorted(ALIASES,key=lambda x:(-len(x),x))
def groups(query):
    """AND between concepts, OR within curated synonyms. Unknown terms literal."""
    if not isinstance(query,str) or len(query)>200:raise ValueError("Invalid search")
    q=norm(query);out=[]
    while q and len(out)<12:
        q=q.lstrip(" ,;\t，；、")
        if not q:break
        match=next((a for a in PHRASES if q.startswith(a) and (len(q)==len(a) or not q[len(a)].isascii() or not q[len(a)].isalnum())),None)
        if match:
            out.append(ALIASES[match]);q=q[len(match):];continue
        m=re.match(r"[^ ,;\t，；、]+",q)
        if not m:break
        token=m[0];out.append((token,));q=q[len(token):]
    return out

def predicate(query,expression):
    """Return parameterized SQL for a caller-owned constant column expression."""
    terms=groups(query)
    sql=" AND ".join("("+" OR ".join("instr("+expression+",?)>0" for _ in g)+")" for g in terms) or "1"
    return sql,tuple(t for g in terms for t in g)
