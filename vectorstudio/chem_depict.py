"""Offline optional RDKit depiction of user-supplied SMILES.

Chemistry is parsed by RDKit, never guessed from a name. Drawing uses native
editable vector glyphs and bonds, not an editable chemical molecular graph.
"""
import argparse,json,math
from pathlib import Path
from xml.etree import ElementTree as ET
from .asset_svg import normalize,build_group
from .svg_document import xml

def depict(smiles,*,width=400,height=300,monochrome=False):
    if not isinstance(smiles,str) or not 1<=len(smiles)<=512 or any(ord(c)<33 or ord(c)>126 for c in smiles):
        raise ValueError("Enter a single ASCII SMILES string (1–512 characters)")
    if type(width) is not int or type(height) is not int or not 120<=width<=800 or not 120<=height<=800:
        raise ValueError("Invalid depiction dimensions")
    try:
        from rdkit import Chem,rdBase
        from rdkit.Chem.Draw import rdMolDraw2D
    except ImportError as exc:raise RuntimeError('Install optional chemistry support: pip install ".[chemistry]"') from exc
    mol=Chem.MolFromSmiles(smiles)
    if mol is None or not 1<=mol.GetNumAtoms()<=120:raise ValueError("Invalid SMILES or molecule exceeds 120 atoms")
    canonical=Chem.MolToSmiles(mol,isomericSmiles=True)
    drawer=rdMolDraw2D.MolDraw2DSVG(width,height)
    options=drawer.drawOptions()
    options.clearBackground=False
    options.bondLineWidth=2
    if monochrome:options.useBWAtomPalette()
    drawer.DrawMolecule(mol);drawer.FinishDrawing()
    root=ET.fromstring(drawer.GetDrawingText())
    # RDKit emits nonvisual SVG profile metadata. Preserve all drawing geometry
    # and pass through the existing bounded, local-only SVG normalization.
    root.attrib.pop("baseProfile",None)
    data,im=normalize(xml(root))
    report={"canonical_smiles":canonical,"atom_count":mol.GetNumAtoms(),"bond_count":mol.GetNumBonds(),"rdkit_version":rdBase.rdkitVersion,"monochrome":bool(monochrome),"atom_labels":"vector glyph outlines","scope":"2D depiction from supplied SMILES; not an editable chemical graph"}
    return data,report

def insert(doc,smiles,box,*,monochrome=False):
    vx,vy,w,h=doc.viewbox
    x,y,X,Y=map(float,box)
    if not all(math.isfinite(v) for v in (x,y,X,Y)) or not(vx<=x<X<=vx+w and vy<=y<Y<=vy+h):raise ValueError("Place inside canvas")
    if doc.root.get("data-vs-locked")=="1" or any(doc.root.get(k) is not None for k in ("transform","style","filter","mask","clip-path")):raise ValueError("Unsupported or locked root")
    data,info=depict(smiles,monochrome=monochrome)
    group=build_group(data,doc.root,(x,y,X,Y))
    group.set("data-vs-chemical-depiction",json.dumps(info,ensure_ascii=True,sort_keys=True,separators=(",",":")))
    key=group.get("id")
    doc.change(lambda:doc.root.append(group))
    return key,info

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("smiles");p.add_argument("--output",type=Path,required=True);p.add_argument("--monochrome",action="store_true")
    a=p.parse_args(argv)
    if a.output.suffix.lower()!=".svg":p.error("Output must be SVG")
    data,info=depict(a.smiles,monochrome=a.monochrome)
    with a.output.open("xb") as f:f.write(data)
    print(json.dumps(info,ensure_ascii=True));return 0
if __name__=="__main__":raise SystemExit(main())
