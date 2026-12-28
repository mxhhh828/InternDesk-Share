"""独立测试入口，不依赖求职者资料。执行时不会打开真实邮箱或实际招聘站点。"""

import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import desk


def main():
    here = Path(__file__).resolve().parent
    if not __debug__:
        raise RuntimeError("请去掉 Python -O 参数后重试")
    with TemporaryDirectory() as temp:
        base = Path(temp)
        shutil.copyfile(here / "sample.json", base / "设置.json")
        desk.BASE = base
        if "--stress" in sys.argv:
            from stress import run

            run()
            return
        suite = unittest.defaultTestLoader.discover(str(here), pattern="test*.py")
        report = unittest.TextTestRunner(verbosity=2).run(suite)
        if not report.wasSuccessful():
            raise SystemExit(1)


if __name__ == "__main__":
    main()
