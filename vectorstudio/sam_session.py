"""Single-dialog local SAM reuse; no cross-session cache."""
from pathlib import Path
from .semantic_masks import load_predictor

class SamSession:
    def __init__(self,loader=None):
        self.loader=loader or load_predictor;self.key=None;self.predictor=None
    def get(self,checkpoint,config,device):
        p=Path(checkpoint)
        if not p.is_file() or p.is_symlink():raise ValueError("Select trusted local SAM weights")
        stat=p.stat()
        key=(str(p.resolve()),stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,stat.st_ino,config,device)
        if self.key!=key or self.predictor is None:
            self.clear()
            self.predictor=self.loader(p,config,device);self.key=key
        return self.predictor
    def run(self,checkpoint,config,device,callback):
        model=self.get(checkpoint,config,device)
        try:return callback(model)
        except Exception:
            self.clear();raise
        finally:
            reset=getattr(model,"reset_predictor",None)
            if reset is not None:
                try:reset()
                except Exception:self.clear();raise
    def clear(self):
        self.predictor=None;self.key=None
