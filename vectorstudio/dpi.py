"""Conservative system-DPI awareness before creating the first Tk window."""
import sys

def enable():
    if sys.platform!="win32":return "platform-default"
    import ctypes
    try:
        hr=ctypes.windll.shcore.SetProcessDpiAwareness(1)
        if hr==0:return "system-aware"
        if hr==-2147024891:return "host-policy"
    except (AttributeError,OSError):pass
    try:
        if ctypes.windll.user32.SetProcessDPIAware():return "system-aware"
    except (AttributeError,OSError):pass
    return "host-policy"

def window_size(screen,desired,minimum,margin=(48,100)):
    return tuple(min(max(1,int(s)),max(minimum[i],min(desired[i],int(s)-margin[i]))) for i,s in enumerate(screen))
