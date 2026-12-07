"""Portable desktop entry point and allowlisted subprocess routes."""
import sys
import multiprocessing

def main():
    multiprocessing.freeze_support()
    if len(sys.argv)>1:
        mode=sys.argv[1]
        if mode=="--worker-trace":
            from vectorstudio.cli import main as cli
            # argparse expects normal argv without the worker switch.
            sys.argv=[sys.argv[0],*sys.argv[2:]]
            if not sys.argv[1:] or sys.argv[1]!="trace":
                raise SystemExit("Packaged trace worker only accepts trace")
            return cli()
        if mode=="--worker-codex":
            from vectorstudio.codex_skill import main as codex
            if len(sys.argv)<3 or sys.argv[2]!="reconstruct":
                raise SystemExit("Packaged Codex worker only accepts reconstruct")
            return codex(sys.argv[2:])
        if mode=="--startup-probe" and len(sys.argv)==2:
            from vectorstudio.package_startup import run
            return run()
        if mode=="--self-test" and len(sys.argv)==2:
            from vectorstudio.package_smoke import run
            return run()
        if mode=="--local-web":
            from vectorstudio.local_web import main as web_main
            return web_main(sys.argv[2:])
        raise SystemExit("Unknown launch option")
    from vectorstudio.desktop import main as desktop
    desktop()
    return 0

if __name__=="__main__":raise SystemExit(main())
