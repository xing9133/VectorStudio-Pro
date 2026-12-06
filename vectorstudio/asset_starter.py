"""Small original geometric starter symbols; not a third-party icon corpus."""
from .asset_library import Library

def svg(content):
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80" viewBox="0 0 120 80">'+content+'</svg>').encode("utf-8")

ITEMS=(
("线粒体 Mitochondrion","细胞器","mitochondria organelle",'<ellipse cx="60" cy="40" rx="54" ry="32" fill="#edc39c" stroke="#aa6849" stroke-width="2"/><ellipse cx="60" cy="40" rx="46" ry="25" fill="#f9e1c7" stroke="#b97b56" stroke-width="2"/><path d="M22 40 Q29 9 37 40 T52 40 T67 40 T82 40 T97 40" stroke="#b97b56" stroke-width="4" fill="none" stroke-linecap="round"/>'),
("细胞核 Nucleus","细胞器","nuclear nucleus",'<ellipse cx="60" cy="40" rx="48" ry="34" fill="#d4d7ed" stroke="#7d87b0" stroke-width="2"/><ellipse cx="60" cy="40" rx="42" ry="28" fill="#e3e5f3" stroke="#a0a7c4"/><circle cx="68" cy="39" r="13" fill="#9299c1"/>'),
("囊泡 Vesicle","细胞器","vesicle endosome",'<circle cx="60" cy="40" r="32" fill="#d9ebe4" stroke="#69998b" stroke-width="3"/><circle cx="60" cy="40" r="25" fill="#eff7f3" stroke="#91b7aa"/><circle cx="50" cy="33" r="6" fill="#6aa99b"/><circle cx="71" cy="46" r="5" fill="#90b8a4"/>'),
("细胞 Cell","细胞","cell membrane",'<path d="M8 40 Q8 8 45 7 Q81 1 105 22 Q119 35 107 56 Q91 80 49 74 Q9 72 8 40Z" fill="#dcebe6" stroke="#639c8c" stroke-width="2"/><ellipse cx="55" cy="40" rx="22" ry="16" fill="#b2bce0" stroke="#7886b5" stroke-width="2"/>'),
("膜受体 Receptor","分子","membrane receptor",'<path d="M10 35 H110 M10 45 H110" stroke="#89a9bf" stroke-width="3"/><path d="M40 10 L60 28 L80 10 M60 28 V62" fill="none" stroke="#6279ad" stroke-width="8" stroke-linecap="round"/><path d="M48 68 H72" stroke="#6279ad" stroke-width="4" stroke-linecap="round"/>'),
("蛋白节点 Protein","分子","protein node",'<rect x="10" y="15" width="100" height="50" rx="17" fill="#d6e7f2" stroke="#6a93b0" stroke-width="2"/>'),
("流程框 Process","流程图","process node rectangle",'<rect x="5" y="6" width="110" height="68" rx="8" fill="#e5edf5" stroke="#738aa4" stroke-width="2"/>'),
("判断节点 Decision","流程图","decision diamond",'<path d="M60 4 L115 40 L60 76 L5 40Z" fill="#f5e5cc" stroke="#b28c59" stroke-width="2"/>'),
("激活箭头 Arrow","连接符","arrow activation",'<path d="M8 40 H108 M91 26 L108 40 L91 54" stroke="#4b637b" stroke-width="4" fill="none" stroke-linejoin="round" stroke-linecap="round"/>'),
("抑制线 Inhibition","连接符","inhibition t-bar",'<path d="M8 40 H106 M106 23 V57" stroke="#b36d69" stroke-width="4" fill="none" stroke-linecap="round"/>'),
)
def seed(library):
    added=0
    for name,category,tags,body in ITEMS:
        _,new=library.add(svg(body),name,category,tags,"VectorStudio original geometric starter","Original project symbol; no third-party asset")
        added+=int(new)
    return added
