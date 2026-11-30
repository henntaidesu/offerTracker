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

    # 解压目录挂久了会被系统清理掏空（见 meipass_lock.py），所以占住它排在加载 app 之前；
    # 清上次的残留必须在占住之后，它靠「活着的实例都占着文件」来分辨死活。
    # 只在服务进程里做：爬虫子进程复用的是同一个解压目录，而且它的 stdout 是给父进程读的 JSON。
    # 开发态什么都不做；失败也不拦着启动——大不了回到没占住时的样子。
    try:
        from meipass_lock import bundle_in_place, lock_bundle, sweep_stale

        locked, swept = lock_bundle(), sweep_stale()
        if locked:
            print(f"已占住解压目录里的 {locked} 个文件，系统清理删不掉：{sys._MEIPASS}")
        if not bundle_in_place():
            print(f"警告：解压目录没落在 exe 旁边的 runtime 里，而是跟着当前工作目录跑了：{sys._MEIPASS}"
                  " —— 多半是升级 PyInstaller 后 _PYI_ARCHIVE_FILE 没了，见 meipass_lock.py")
        if swept:
            print(f"已清掉 {swept} 份上次没退干净留下的解压目录")
    except Exception:  # noqa: BLE001
        pass

    import uvicorn

    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=10010)


if __name__ == "__main__":
    main()
