import argparse

def main():
    parser=argparse.ArgumentParser(description='Symforge')
    parser.add_argument('--preset',help='Generate procedural preset (use --output to render)')
    parser.add_argument('--project',help='Open .nsa in headless mode')
    parser.add_argument('--output',help='Headless output: .nsa .png .svg .txt .gif .mp4 .py')
    parser.add_argument('--cols',type=int,default=120);parser.add_argument('--rows',type=int,default=80)
    args=parser.parse_args()
    if args.output:
        from pathlib import Path
        from studio.model import Project
        from studio.procedural import generate
        from studio.export import export_png,export_svg,export_txt,export_animation,export_python
        p=Project.load(args.project) if args.project else generate(args.preset or 'Black hole',args.cols,args.rows);p.validate()
        suffix=Path(args.output).suffix.lower()
        if suffix=='.nsa':p.save(args.output)
        else:{'.png':export_png,'.svg':export_svg,'.txt':export_txt,'.gif':export_animation,'.mp4':export_animation,'.py':export_python}[suffix](p,args.output)
        return 0
    from studio.ui import run
    return run()

if __name__=='__main__':raise SystemExit(main())
