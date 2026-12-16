a = Analysis(['desktop.py'], pathex=['src'], datas=[('ui/dist', 'ui')], hiddenimports=['uvicorn','uvicorn.logging','uvicorn.loops.auto','uvicorn.protocols.http.auto','uvicorn.protocols.websockets.auto','uvicorn.lifespan.on','fastapi','multipart','playwright'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name='Web2MCPForge', console=False, upx=False)
