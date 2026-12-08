import argparse
from pathlib import Path
import sys

from downloader import Cancelled, Options, VERSION, run


def main():
    parser=argparse.ArgumentParser(description='Street View link → panorama PNG and six calibrated cube faces')
    parser.add_argument('--url',help='Google Street View URL')
    parser.add_argument('--image',type=Path,help='Open a previously downloaded panorama in the photo editor')
    parser.add_argument('--output',type=Path,default=Path.home()/'Downloads'/'StreetView')
    parser.add_argument('--cli',action='store_true',help='Collect without opening the desktop window')
    parser.add_argument('--zoom',type=int,choices=[3,4,5],default=4)
    parser.add_argument('--cube-size',type=int,choices=[1024,1280,2048],default=1280)
    parser.add_argument('--only',choices=['both','panorama','cube'],default='both')
    parser.add_argument('--version',action='version',version=VERSION)
    args=parser.parse_args()
    if args.cli:
        if not args.url:parser.error('--cli needs --url')
        try:
            folder,_=run(args.url,Options(args.output,args.zoom,args.cube_size,args.only!='cube',args.only!='panorama'),lambda stage,done,total,message:print(message,flush=True))
            print(folder)
        except (Exception,KeyboardInterrupt) as error:
            if sys.stderr:print(f'실패: {error}',file=sys.stderr)
            raise SystemExit(1)
    else:
        from app import launch
        launch(args.url or '',args.output,args.image)


if __name__=='__main__':main()
