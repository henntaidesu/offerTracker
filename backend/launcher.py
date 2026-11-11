"""PyInstaller 入口（OfferManager.exe）。

- 无参数：启动 API + 已构建的前端，监听 http://127.0.0.1:10010
- --run-module <模块名>：作为爬虫子进程运行（见 app/sync/base.py）
"""
import runpy
import sys


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--run-module":
        runpy.run_module(sys.argv[2], run_name="__main__", alter_sys=True)
        return

    import uvicorn

    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=10010)


if __name__ == "__main__":
    main()
