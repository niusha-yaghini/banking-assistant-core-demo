"""Run V2 + V3 on Windows with psycopg-compatible selector event loop.
Usage: python -m scripts.run_v3 --host 0.0.0.0 --port 8000
"""
import argparse
import asyncio
import os
import uvicorn

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--host',default='127.0.0.1')
    parser.add_argument('--port',type=int,default=8000)
    args=parser.parse_args()
    server = uvicorn.Server(uvicorn.Config('app.main:app', host=args.host, port=args.port,
                                          proxy_headers=False, loop='none', workers=1))
    # Calling serve() directly avoids Uvicorn overriding the Windows loop factory.
    if os.name == 'nt':
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        asyncio.run(server.serve())
