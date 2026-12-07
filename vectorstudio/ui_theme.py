"""Shared lightweight desktop design tokens. No new runtime dependencies."""
import tkinter.font as tkfont
from tkinter import ttk

BG="#f5f7fa"
WHITE="#ffffff"
INK="#17283d"
MUTED="#53677c"
BORDER="#dce4ef"
ACCENT="#2864dc"
NAV="#1b3045"
NAV_HOVER="#29445f"
CANVAS="#edf1f5"

def install(root):
    root.configure(bg=BG)
    style=ttk.Style(root)
    style.theme_use("clam")
    family=tkfont.nametofont("TkDefaultFont").actual("family")
    available=set(tkfont.families(root))
    # Prefer a real installed Chinese UI font, never require downloads.
    family=next((f for f in ("Microsoft YaHei UI","Microsoft YaHei","Noto Sans CJK SC","PingFang SC") if f in available),family)
    for key in ("TkDefaultFont","TkTextFont","TkMenuFont","TkHeadingFont","TkCaptionFont"):
        try:tkfont.nametofont(key).configure(family=family,size=10)
        except Exception:pass
    style.configure(".",font=(family,10),background=BG,foreground=INK)
    style.configure("TFrame",background=BG)
    style.configure("TLabel",background=BG,foreground=INK)
    style.configure("TButton",padding=(9,6),background=WHITE,foreground=INK,bordercolor=BORDER,lightcolor=WHITE,darkcolor=WHITE,relief="flat")
    style.map("TButton",background=[("disabled","#edf1f5"),("pressed","#dbe7fa"),("active","#e5edfb")],foreground=[("disabled","#94a2b4")])
    style.configure("Primary.TButton",background=ACCENT,foreground=WHITE,bordercolor=ACCENT,lightcolor=ACCENT,darkcolor=ACCENT,padding=(12,8),font=(family,10,"bold"))
    style.map("Primary.TButton",background=[("disabled","#d8e0ec"),("pressed","#174bb5"),("active","#2157c4")],foreground=[("disabled","#91a0b4"),("!disabled",WHITE)])
    style.configure("Nav.TFrame",background=NAV)
    style.configure("Nav.TLabel",background=NAV,foreground="#b5c5d8",font=(family,9))
    style.configure("Brand.TLabel",background=NAV,foreground=WHITE,font=(family,17,"bold"))
    style.configure("Nav.TButton",background=NAV,foreground="#e3ebf5",bordercolor=NAV,lightcolor=NAV,darkcolor=NAV,anchor="w",padding=(12,9),relief="flat")
    style.map("Nav.TButton",background=[("active",NAV_HOVER),("pressed",NAV_HOVER)],foreground=[("disabled","#75879c")])
    style.configure("Card.TFrame",background=WHITE)
    style.configure("Card.TLabel",background=WHITE,foreground=INK)
    style.configure("CardTitle.TLabel",background=WHITE,foreground=INK,font=(family,12,"bold"))
    style.configure("PaneTitle.TLabel",background="#e3eaf2",foreground=INK,font=(family,11,"bold"))
    style.configure("Status.TLabel",background=WHITE,foreground=MUTED,font=(family,9))
    style.configure("Muted.TLabel",foreground=MUTED,background=BG,font=(family,9))
    style.configure("CardMuted.TLabel",foreground=MUTED,background=WHITE,font=(family,9))
    style.configure("Title.TLabel",foreground=INK,background=BG,font=(family,18,"bold"))
    style.configure("Card.TCheckbutton",background=WHITE,foreground=INK,padding=(0,4))
    style.map("Card.TCheckbutton",background=[("active",WHITE)])
    style.configure("TCombobox",fieldbackground=WHITE,background=WHITE,bordercolor=BORDER,padding=5)
    style.map("TCombobox",fieldbackground=[("readonly",WHITE),("disabled","#edf1f5")],foreground=[("disabled","#94a2b4"),("readonly",INK)])
    style.configure("TMenubutton",background=WHITE,foreground=INK,bordercolor=BORDER,padding=(10,6),relief="flat")
    style.map("TMenubutton",background=[("active","#e5edfb")])
    style.configure("TEntry",fieldbackground=WHITE,bordercolor=BORDER,padding=4)
    for orientation in ("Horizontal","Vertical"):
        style.configure(orientation+".TScrollbar",background="#c5d1df",troughcolor="#edf2f7",bordercolor=BG,arrowsize=12)
    style.configure("TPanedwindow",background=BG)
    style.configure("Treeview",background=WHITE,fieldbackground=WHITE,foreground=INK,rowheight=30,bordercolor=BORDER)
    style.configure("Treeview.Heading",background="#e8eef6",foreground=INK,font=(family,10,"bold"),padding=5)
    style.map("Treeview",background=[("selected","#dce9fd")],foreground=[("selected","#163a77")])
    style.configure("TNotebook",background=BG,borderwidth=0)
    style.configure("TNotebook.Tab",padding=(10,7),background="#e8eef6")
    style.map("TNotebook.Tab",background=[("selected",WHITE)],foreground=[("selected",ACCENT)])
    style.configure("TLabelframe",background=WHITE,bordercolor=BORDER)
    style.configure("TLabelframe.Label",background=WHITE,foreground=INK,font=(family,10,"bold"))
    style.configure("Horizontal.TProgressbar",background=ACCENT,troughcolor="#dde6f3",bordercolor=BG)
    return style
