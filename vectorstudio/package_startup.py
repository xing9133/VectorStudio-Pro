"""Private release diagnostic: actual Tk first-frame and default-engine probe."""
import json,time

def run():
    start=time.perf_counter()
    from .dpi import enable
    dpi=enable()
    import tkinter as tk
    from .desktop import Desktop
    root=tk.Tk()
    app=None
    try:
        app=Desktop(root)
        root.update_idletasks();root.update()
        if not root.winfo_viewable():raise RuntimeError("Main window not mapped")
        first_ms=(time.perf_counter()-start)*1000
        default=app.engine_choice.get()
        if default!="cell-precision-64":raise RuntimeError("Packaged default engine differs")
        result={"startup_probe":"PASS","python_first_frame_ms":first_ms,"default_engine":default,
                "window_size":[root.winfo_width(),root.winfo_height()],
                "screen_size":[root.winfo_screenwidth(),root.winfo_screenheight()],
                "dpi_awareness":dpi,"tk_scaling":float(root.tk.call("tk","scaling"))}
        print(json.dumps(result,ensure_ascii=True),flush=True)
        return 0
    finally:
        if app is not None:app.close()
        else:root.destroy()
