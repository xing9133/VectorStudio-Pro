"""One-frame GUI display cache; exported SVG and native renderer unchanged.

The supplied PIL frames must be treated as immutable. The editor replaces
its preview with a new frame after every committed document mutation.
"""
from PIL import Image,ImageTk

class Surface:
    def __init__(self):
        self.source=None;self.overlay=None;self.size=None;self.photo=None
    def clear(self):
        self.source=None;self.overlay=None;self.size=None;self.photo=None
    def get(self,source,size,master,*,overlay=None):
        size=tuple(size)
        if self.source is source and self.overlay is overlay and self.size==size and self.photo is not None:
            return self.photo
        from .svg_document import white
        # Flatten BEFORE downsampling as in the editor's existing display.
        base=white(source)
        if overlay is not None:
            base=Image.blend(white(overlay.resize(source.size)),base,.5)
        shown=base.resize(size,Image.Resampling.LANCZOS)
        photo=ImageTk.PhotoImage(shown,master=master)
        self.source=source;self.overlay=overlay;self.size=size;self.photo=photo
        return photo

    def thumbnail(self,source,box,master):
        key=("thumbnail",*box)
        if self.source is source and self.overlay is None and self.size==key and self.photo is not None:
            return self.photo
        im=source.copy();im.thumbnail(box,Image.Resampling.LANCZOS)
        card=Image.new("RGBA",im.size,"white");card.alpha_composite(im)
        photo=ImageTk.PhotoImage(card,master=master)
        self.source=source;self.overlay=None;self.size=key;self.photo=photo
        return photo

class IdleRedraw:
    """Coalesce Tk configure storms into one paint, with safe cancellation."""
    def __init__(self,widget,callback):
        self.widget=widget;self.callback=callback;self.pending=None
        widget.bind("<Destroy>",self.destroy,add="+")
    def request(self):
        if self.pending is None:self.pending=self.widget.after_idle(self.flush)
    def flush(self):
        self.pending=None
        if self.widget.winfo_exists():self.callback()
    def cancel(self):
        if self.pending is not None:
            try:self.widget.after_cancel(self.pending)
            except Exception:pass
            self.pending=None
    def destroy(self,event):
        if event.widget is self.widget:self.cancel()
